"""The OmniAnalyzer command line.

The ``demo`` command is the Phase 1 acceptance test made executable: it loads a
real CSV, applies five operations, traces one output cell back to its source rows,
replays the pipeline and compares the hashes. Nothing in the output is claimed
unless the code computed it.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import typer

from omni import ENGINE_VERSION, __version__
from omni import schema_export as exporter
from omni.audit.trail import AuditTrail
from omni.branding.counts import count_of
from omni.dataset.frame import Dataset, load_csv
from omni.lineage.graph import LineageGraph
from omni.lineage.models import LineageNode, NodeKind
from omni.oplog.engine import Engine, OperationLog, Pipeline, Step
from omni.provenance.models import Actor, ActorKind

if TYPE_CHECKING:
    from omni.licensing import RevocationCheck, TrustedKeys

app = typer.Typer(add_completion=False, help="OmniAnalyzer command line")


@app.callback()
def _licence_gate(ctx: typer.Context) -> None:
    """Refuse a data command when this installation's licence does not verify."""
    from omni.commercial.guards import FeatureBlockedError, require_cli  # noqa: PLC0415 - keeps startup light
    from omni.connectors.licensing import guard_from_environment, install_guard  # noqa: PLC0415

    # The database-import gate is read once, at start-up, from the licence the
    # environment names: a connector opened later asks the installed guard and
    # never reads the environment itself.
    guard = guard_from_environment()
    if guard is not None:
        install_guard(guard)
    try:
        require_cli(ctx.invoked_subcommand or "")
    except FeatureBlockedError as refusal:
        typer.echo(refusal.message, err=True)
        raise typer.Exit(code=2) from refusal


schema_app = typer.Typer(help="JSON Schema export and drift check")
app.add_typer(schema_app, name="schema")

DEFAULT_CSV = Path("examples/sales.csv")


def _demo_pipeline() -> Pipeline:
    """The five operations of the acceptance scenario."""
    return Pipeline(
        name="phase1-demo",
        steps=(
            Step("filter", {"column": "qty", "operator": "ge", "value": 2}),
            Step(
                "with_column",
                {
                    "name": "line_total",
                    "expr": {"op": "mul", "args": [{"col": "qty"}, {"col": "unit_price"}]},
                },
            ),
            Step("group_by", {"keys": ["region"], "measures": {"total": "line_total"}}),
            Step("sort_by", {"keys": [{"column": "total", "descending": True}]}),
            Step("head", {"n": 3}),
        ),
    )


def _source_node(dataset: Dataset) -> LineageNode:
    source = next(iter(dataset.sources.values()))
    return LineageNode(
        node_id=dataset.lineage_node_id,
        kind=NodeKind.SOURCE,
        label=Path(source.uri).name,
        content_hash=source.sha256,
        created_at=datetime.now(UTC),
        engine_version=ENGINE_VERSION,
        attributes={"uri": source.uri, "size_bytes": str(source.size_bytes)},
    )


@app.command()
def version() -> None:
    """Print the engine version, and whether this build can verify a licence."""
    typer.echo(f"omni {__version__} (engine {ENGINE_VERSION})")
    # A build without the vendor's public key cannot tell a real licence from a
    # forged one, so it must say so where a person looks: --version and the About
    # screen. The build warns too; a warning that only lives in a build log is not
    # a warning the buyer ever sees.
    from omni.commercial.activation import trusted_key_count  # noqa: PLC0415 - cheap, but not free

    if trusted_key_count() == 0:
        typer.echo("نسخة بلا مفتاح ثقة — الطبقة التجارية مش متفعلة")


@app.command()
def packs() -> None:
    """Load every domain pack and check every tax pack; print what actually loaded."""
    from omni.domain import loader  # noqa: PLC0415 - loaded when the command is asked for
    from omni.fiscal import integrity  # noqa: PLC0415

    counts = {"domain": loader.summary(), "fiscal": integrity.summary()}
    typer.echo(json.dumps(counts, ensure_ascii=False, indent=2))


@app.command()
def demo(  # noqa: PLR0915 - one linear scenario, kept readable end to end
    csv_path: Path = typer.Option(DEFAULT_CSV, "--csv", help="CSV file to analyse"),
    as_json: bool = typer.Option(False, "--json", help="machine readable output"),
) -> None:
    """Run the Phase 1 acceptance scenario end to end."""
    if not csv_path.is_file():
        typer.echo(f"ملف غير موجود: {csv_path}", err=True)
        raise typer.Exit(code=2)

    loaded = load_csv(csv_path, source_id=f"src-{csv_path.stem}", lineage_node_id="node:source")
    graph = LineageGraph()
    graph.add_node(_source_node(loaded))
    log = OperationLog()
    audit = AuditTrail()
    engine = Engine(
        graph=graph,
        log=log,
        actor=Actor(kind=ActorKind.USER, actor_id="cli", display_name="CLI"),
    )
    audit.record(
        actor="cli",
        action="open",
        target=loaded.sources[next(iter(loaded.sources))].uri,
        details={"sha256": loaded.content_hash, "rows": loaded.num_rows},
    )

    pipeline = _demo_pipeline()
    result = engine.run(loaded, pipeline)
    audit.record(
        actor="cli",
        action="run_pipeline",
        target=pipeline.pipeline_id,
        details={"steps": len(pipeline.steps), "output_hash": result.content_hash},
    )

    provenance = result.provenance_for(0, "total")
    trace = provenance.one_click_trace()
    ancestors = [step.node for step in graph.trace(result.lineage_node_id)]

    replayed = engine.replay(
        pipeline,
        expected_hash=result.content_hash,
        rebuild=lambda: load_csv(
            csv_path, source_id=f"src-{csv_path.stem}", lineage_node_id="node:source"
        ),
    )
    audit.record(
        actor="cli",
        action="replay",
        target=pipeline.pipeline_id,
        details={"ok": replayed.ok, "actual": replayed.actual_hash},
    )
    audit_ok, broken_at = audit.verify()

    payload: dict[str, Any] = {
        "engine_version": ENGINE_VERSION,
        "source": {
            "path": str(csv_path),
            "sha256": next(iter(loaded.sources.values())).sha256,
            "rows": loaded.num_rows,
            "columns": loaded.column_names,
            "schema": loaded.schema.to_dict(),
        },
        "pipeline": pipeline.to_dict(),
        "operations": [operation.to_dict() for operation in log.entries],
        "output": {
            "dataset_id": result.dataset_id,
            "content_hash": result.content_hash,
            "rows": result.num_rows,
            "columns": result.column_names,
            "data": [
                {key: (str(value) if value is not None else None) for key, value in row.items()}
                for row in result.table.to_pylist()
            ],
        },
        "trace": {
            "cell": {"row": 0, "column": "total", "value": str(result.table["total"][0].as_py())},
            "provenance": trace,
            "lineage_nodes": [
                {"node_id": node.node_id, "kind": node.kind.value, "label": node.label}
                for node in ancestors
            ],
            "source_rows": [
                {"source_id": cell.source_id, "line": cell.line} for cell in result.origins[0].cells
            ],
        },
        "replay": replayed.to_dict(),
        "operation_log": {"head": log.head, "verified": log.verify()},
        "audit": {"events": len(audit.events), "verified": audit_ok, "broken_at": broken_at},
    }

    if as_json:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
        raise typer.Exit(code=0 if replayed.ok else 1)

    typer.echo("OmniAnalyzer — عرض المرحلة 1 (Core data model)")
    typer.echo("=" * 62)
    typer.echo(
        f"المصدر: {csv_path} — {loaded.num_rows} صفًا — sha256 {payload['source']['sha256'][:16]}"
    )
    typer.echo(f"المخطط: {payload['source']['schema']}")
    typer.echo("")
    typer.echo(f"خط العمليات ({len(pipeline.steps)} عمليات):")
    for index, operation in enumerate(log.entries, start=1):
        params = json.dumps(operation.params, ensure_ascii=False)[:70]
        typer.echo(f"  {index}. {operation.step:<12} {params}")
        typer.echo(f"     {operation.input_hash[:12]} -> {operation.output_hash[:12]}")
    typer.echo("")
    typer.echo("الناتج:")
    for row in payload["output"]["data"]:
        typer.echo(f"  {row['region']:<12} {row['total']}")
    typer.echo(f"  hash الناتج: {result.content_hash}")
    typer.echo("")
    typer.echo("تتبّع الخلية (row 0, total):")
    typer.echo(f"  القيمة: {payload['trace']['cell']['value']}")
    typer.echo(f"  الموقع: {trace['location']}")
    typer.echo(f"  الطريقة: {trace['method']['name']} عبر {trace['method']['tool']}")
    confidence = trace["confidence"]
    typer.echo(
        f"  الثقة: {confidence['score']} ({confidence['basis']})"
        f" — مراجعة مطلوبة: {confidence['review_required']}"
    )
    typer.echo(f"  التحويلات: {trace['transformations']}")
    typer.echo(f"  صفوف المصدر: {payload['trace']['source_rows']}")
    typer.echo(f"  عقد الـlineage: {len(ancestors)}")
    typer.echo("")
    typer.echo("إعادة التشغيل:")
    typer.echo(f"  hash متوقع: {replayed.expected_hash}")
    typer.echo(f"  hash فعلي:  {replayed.actual_hash}")
    typer.echo(f"  مطابق: {'نعم' if replayed.ok else 'لا'}")
    typer.echo("")
    chain_ok = log.verify()
    typer.echo(
        f"سجل العمليات: {len(log.entries)} عملية — السلسلة سليمة: {chain_ok} — head {log.head[:16]}"
    )
    typer.echo(f"سجل التدقيق: {len(audit.events)} حدثًا — سليم: {audit_ok}")
    if not replayed.ok:
        typer.echo("النتيجة غير قابلة لإعادة الإنتاج — لا تُصدَّر.", err=True)
        raise typer.Exit(code=1)


@schema_app.command("export")
def schema_export(out: Path = typer.Option(Path("schemas"), "--out")) -> None:
    """Write the JSON Schemas of every contract."""
    for path in exporter.export_all(out):
        typer.echo(f"wrote {path}")


@schema_app.command("check")
def schema_check(out: Path = typer.Option(Path("schemas"), "--out")) -> None:
    """Fail when the committed schemas drift from the models."""
    problems = exporter.find_drift(out)
    for problem in problems:
        typer.echo(f"DRIFT {problem}", err=True)
    if problems:
        raise typer.Exit(code=1)
    typer.echo(f"schemas up to date ({len(exporter.REGISTRY)} files)")


# ---------------------------------------------------------------------------
# Phase 2: storage, catalog, caching
# ---------------------------------------------------------------------------

store_app = typer.Typer(add_completion=False, help="مخزن المحتوى المعنون بالمحتوى")
project_app = typer.Typer(add_completion=False, help="ملفات المشاريع")
bench_app = typer.Typer(add_completion=False, help="قياسات خارج الذاكرة")

app.add_typer(store_app, name="store")
app.add_typer(project_app, name="project")
app.add_typer(bench_app, name="bench")


@store_app.command("put")
def store_put(
    path: Path = typer.Argument(..., help="الملف المطلوب تخزينه"),
    root: Path = typer.Option(Path(".omni-store"), "--root", help="جذر المخزن"),
    media_type: str = typer.Option("application/octet-stream", "--media-type"),
) -> None:
    """Store a file and print its content key."""
    from omni.storage.store import ContentAddressedStore  # noqa: PLC0415

    store = ContentAddressedStore(root)
    entry = store.put_file(path, media_type=media_type)
    typer.echo(json.dumps(entry.to_dict(), ensure_ascii=False, indent=2))


@store_app.command("get")
def store_get(
    key: str = typer.Argument(..., help="مفتاح المحتوى"),
    out: Path = typer.Option(..., "--out", help="مسار الإخراج"),
    root: Path = typer.Option(Path(".omni-store"), "--root"),
) -> None:
    """Materialise an object and verify its hash on the way out."""
    from omni.storage.store import ContentAddressedStore  # noqa: PLC0415

    store = ContentAddressedStore(root)
    target = store.get_to_file(key, out)
    typer.echo(f"wrote {target} ({target.stat().st_size} bytes, hash verified)")


@store_app.command("stats")
def store_stats(root: Path = typer.Option(Path(".omni-store"), "--root")) -> None:
    """Print object counts and byte totals."""
    from omni.storage.store import ContentAddressedStore  # noqa: PLC0415

    store = ContentAddressedStore(root)
    typer.echo(json.dumps(store.stats(), indent=2))


def _show_recovery_key(text: str) -> None:
    """Print the recovery key once, in a form a person can copy onto paper."""
    typer.echo("مفتاح الاسترجاع — اكتبه على ورق دلوقتي، ومش هيتعرض تاني:")
    typer.echo(text)


def _prove_recovery_written(text: str) -> bool:
    """Ask for three groups of the key back: the only proof the paper exists."""
    from omni.storage.recovery import KeyRecoveryError, require_confirmation  # noqa: PLC0415

    _show_recovery_key(text)
    try:
        require_confirmation(text, lambda index: typer.prompt(f"اكتب المجموعة {index + 1}"))
    except KeyRecoveryError as error:
        typer.echo(str(error), err=True)
        return False
    return True


@project_app.command("init")
def project_init(
    root: Path = typer.Argument(..., help="مسار المشروع الجديد"),
    name: str = typer.Option("مشروع", "--name"),
    encrypt: bool = typer.Option(False, "--encrypt", help="تشفير عند التخزين"),
) -> None:
    """Create a project directory (manifest, catalog, store).

    With ``--encrypt`` the project is only created after the recovery key has
    been typed back: a project nobody can recover is worse than no project.
    """
    from omni.storage.project import Project  # noqa: PLC0415
    from omni.storage.recovery import KeyRecoveryError  # noqa: PLC0415

    try:
        project = Project.create(
            root,
            name,
            encrypt=encrypt,
            recovery_proof=_prove_recovery_written if encrypt else None,
        )
    except KeyRecoveryError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=1) from error
    typer.echo(json.dumps(project.info(), ensure_ascii=False, indent=2))
    project.close()


@project_app.command("recovery-key")
def project_recovery_key(root: Path = typer.Argument(...)) -> None:
    """Print a fresh recovery key for an existing project, and show it once."""
    from omni.storage.project import Project  # noqa: PLC0415
    from omni.storage.recovery import KeyRecoveryError  # noqa: PLC0415

    project = Project.open(root)
    try:
        text = project.issue_recovery_key()
    except KeyRecoveryError as error:
        typer.echo(str(error), err=True)
        project.close()
        raise typer.Exit(code=1) from error
    _show_recovery_key(text)
    project.close()


@project_app.command("info")
def project_info(root: Path = typer.Argument(...)) -> None:
    """Open a project and print its state, including any recovery notes."""
    from omni.storage.project import Project  # noqa: PLC0415

    project = Project.open(root)
    typer.echo(json.dumps(project.info(), ensure_ascii=False, indent=2))
    project.close()


def _project_name(root: Path) -> str:
    """The name in the manifest, or the directory name when there is no manifest.

    The name is what the person types to confirm a delete, so it has to come from
    the project itself and not from a flag: a wrong path with the right flag would
    otherwise confirm the wrong project.
    """
    manifest = root / "manifest.json"
    if manifest.exists():
        try:
            payload = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return root.name
        if isinstance(payload, dict):
            name = payload.get("name")
            if isinstance(name, str) and name:
                return name
    return root.name


@project_app.command("delete")
def project_delete(  # noqa: PLR0917 - the arguments are the parts of one delete
    root: Path = typer.Argument(..., help="مسار المشروع"),
    purge_now: bool = typer.Option(False, "--purge", help="احذف المشروع وكل النسخ المعروفة"),
    confirm: str = typer.Option("", "--confirm", help="اكتب اسم المشروع بالحرف للتأكيد"),
    exports: list[Path] = typer.Option([], "--exports", help="مجلد تصدير أنشأه البرنامج"),
    logs: list[Path] = typer.Option([], "--logs", help="مجلد سجلات التشغيل"),
    crashes: list[Path] = typer.Option([], "--crashes", help="مجلد ملفات الأعطال"),
    cache: list[Path] = typer.Option([], "--cache", help="مجلد الكاش والصور المصغّرة"),
    recent_projects: Path | None = typer.Option(
        None, "--recent-projects", help="ملف قائمة المشاريع الأخيرة"
    ),
    force: bool = typer.Option(False, "--force", help="اسمح بحذف مجلد بلا manifest.json"),
) -> None:
    """Say what a delete would remove; remove it only with --purge and the name.

    The plan is printed first and nothing is touched: a person reads the list, then
    types the project's own name. ``--purge`` alone is not consent, and neither is
    a directory that happens to be on the command line.
    """
    from omni.security.purge import PurgeRefusedError, PurgeRequest, purge  # noqa: PLC0415

    name = _project_name(root)
    extras = (*exports, *logs, *crashes, *cache)
    typer.echo(f"المشروع: {name} — {root}")
    for path in (root, *extras):
        typer.echo(f"هيتم حذفه: {path}")
    if recent_projects is not None:
        typer.echo(f"هيتم مسح مدخل المشروع من: {recent_projects}")
    if not purge_now:
        typer.echo("لسه محصلش حذف. أضف --purge واكتب اسم المشروع في --confirm.")
        return
    if confirm != name:
        typer.echo(
            f"التأكيد مطلوب: اكتب اسم المشروع «{name}» بالحرف في --confirm.",
            err=True,
        )
        raise typer.Exit(code=2)
    try:
        report = purge(
            PurgeRequest(
                project_root=root,
                extra_paths=extras,
                recent_projects_file=recent_projects,
                force=force,
            )
        )
    except PurgeRefusedError as refusal:
        typer.echo(f"مرفوض: {refusal.message}", err=True)
        raise typer.Exit(code=2) from refusal
    typer.echo(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))


@project_app.command("commit-csv")
def project_commit_csv(
    root: Path = typer.Argument(...),
    dataset: str = typer.Option(..., "--dataset", help="اسم/معرّف الجدول"),
    csv_path: Path = typer.Option(..., "--csv"),
    operation_id: str | None = typer.Option(None, "--operation-id"),
) -> None:
    """Load a CSV, commit it as a new version and print the version row."""
    from omni.storage.project import Project  # noqa: PLC0415

    project = Project.open(root)
    loaded = load_csv(csv_path)
    if project.catalog.dataset_row(dataset) is None:
        # Register the dataset under the name the caller typed. Without the id the
        # versioning layer mints a random one, and the commit below cannot find it.
        project.versions.create_dataset(dataset, dataset_id=dataset)
    # commit_table stores an Arrow table; a loaded CSV is a Dataset wrapping one,
    # and its own schema is not the Arrow schema the IPC writer needs.
    # The version's content hash has to describe the bytes that are stored and
    # later compared: the Arrow payload. The CSV's own hash was recorded here,
    # and the report compares the stored bytes against it, so every report build
    # failed with a mismatch that could never match.
    from omni.storage.cache import table_to_ipc  # noqa: PLC0415

    stored_hash = hashlib.sha256(table_to_ipc(loaded.table)).hexdigest()
    version = project.commit_table(
        dataset,
        loaded.table,
        operation_id=operation_id,
        content_hash=stored_hash,
    )
    typer.echo(json.dumps(version.to_dict(), ensure_ascii=False, indent=2))
    project.close()


@bench_app.command("spill")
def bench_spill(
    rows: int = typer.Option(1_000_000, "--rows"),
    budget_mb: int = typer.Option(64, "--budget-mb"),
    batch_rows: int = typer.Option(100_000, "--batch-rows"),
    workdir: Path = typer.Option(Path(tempfile.gettempdir()) / "omni-bench", "--workdir"),
) -> None:
    """Generate rows, then scan them back under a hard memory budget."""
    from omni.storage.bench import run  # noqa: PLC0415

    report = run(rows, budget_mb=budget_mb, batch_rows=batch_rows, workdir=workdir)
    typer.echo(json.dumps(report, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------------------
# Phase 14: the licence — a signed file, checked offline, and the flags it drives
# ---------------------------------------------------------------------------

licence_app = typer.Typer(add_completion=False, help="ترخيص يعمل بدون إنترنت")
app.add_typer(licence_app, name="licence")

#: Where the trusted public keys are when no folder is passed.
LICENCE_KEYS_ENV = "OMNI_LICENSING_KEYS"


def _trusted_keys(keys_dir: Path | None) -> TrustedKeys:
    """The trusted public keys: the folder given, the env var, or the user's own."""
    from omni.licensing import TrustedKeys  # noqa: PLC0415

    if keys_dir is not None:
        return TrustedKeys.from_directory(keys_dir)
    configured = os.environ.get(LICENCE_KEYS_ENV)
    if configured:
        return TrustedKeys.from_directory(configured)
    default = Path.home() / ".omnianalyzer" / "keys"
    return TrustedKeys.from_directory(default) if default.is_dir() else TrustedKeys.empty()


def _revocation_check(path: Path | None, keys_dir: Path | None) -> RevocationCheck | None:
    """The revocation list the caller passed, verified; ``None`` when none was passed.

    Reading the list is not the same as honouring it: a list that fails its own
    signature carries no revocations, and this function says so out loud instead of
    quietly revoking a paying customer.
    """
    if path is None:
        return None
    from omni.licensing import read_revocation_file  # noqa: PLC0415

    return read_revocation_file(path, _trusted_keys(keys_dir))


def _announce_revocation(check: RevocationCheck | None) -> None:
    """Say on stderr where the list stands, without changing the command's answer."""
    if check is None:
        return
    from omni.licensing import RevocationState  # noqa: PLC0415

    if check.state is RevocationState.VALID:
        return
    if check.state is RevocationState.STALE:
        typer.echo(f"revocation list is stale: {check.message_ar}", err=True)
        return
    typer.echo(f"revocation list ignored ({check.state.value}): {check.message_ar}", err=True)


def _gate_licence(
    licence: Path | None,
    keys_dir: Path | None,
    feature_name: str,
    revocation: Path | None = None,
) -> None:
    """Refuse the command when a licence was passed and it does not grant the feature."""
    if licence is None:
        return
    from omni.licensing import Enforcer, Feature, FeatureNotLicensedError  # noqa: PLC0415

    listed = _revocation_check(revocation, keys_dir)
    _announce_revocation(listed)
    try:
        Enforcer.from_file(licence, _trusted_keys(keys_dir), revocation=listed).require(
            Feature(feature_name)
        )
    except FeatureNotLicensedError as refusal:
        typer.echo(refusal.message, err=True)
        raise typer.Exit(code=2) from refusal


@licence_app.command("check")
def licence_check(
    file: Path = typer.Option(..., "--file", help="ملف الترخيص"),
    keys_dir: Path | None = typer.Option(None, "--keys-dir", help="مجلد المفاتيح العامة"),
    revocation: Path | None = typer.Option(
        None, "--revocation", help="قائمة إلغاء موقّعة: ترخيص أو مفتاح ملغى بيترفض"
    ),
    today: str = typer.Option("", "--today", help="احسب كأن النهارده التاريخ ده (YYYY-MM-DD)"),
) -> None:
    """Verify a licence offline and print where this installation stands."""
    from datetime import date as day  # noqa: PLC0415

    from omni.licensing import read_licence_file  # noqa: PLC0415

    moment = day.fromisoformat(today) if today else None
    listed = _revocation_check(revocation, keys_dir)
    _announce_revocation(listed)
    check = read_licence_file(file, _trusted_keys(keys_dir), now=moment, revocation=listed)
    typer.echo(json.dumps(check.to_dict(), ensure_ascii=False, indent=2))
    if not check.usable:
        raise typer.Exit(code=2)


@licence_app.command("keygen")
def licence_keygen(
    out: Path = typer.Option(..., "--out", help="مجلد هيخرج فيه المفتاحين"),
) -> None:
    """Generate a signing keypair; the private half stays with whoever mints."""
    from omni.licensing import generate_keypair  # noqa: PLC0415

    private_pem, public_pem = generate_keypair()
    out.mkdir(parents=True, exist_ok=True)
    private = out / "vendor-private.pem"
    public = out / "vendor-public.pem"
    private.write_bytes(private_pem)
    private.chmod(0o600)
    public.write_bytes(public_pem)
    typer.echo(json.dumps({"private": str(private), "public": str(public)}, ensure_ascii=False))


@licence_app.command("mint")
def licence_mint(  # noqa: PLR0917 - the arguments are the parts of one licence
    key: Path = typer.Option(..., "--key", help="المفتاح الخاص (PEM)"),
    key_id: str = typer.Option(..., "--key-id", help="رقم المفتاح اللي بيتكتب في الترخيص"),
    holder: str = typer.Option(..., "--holder", help="اسم صاحب الترخيص"),
    edition: str = typer.Option(..., "--edition", help="trial/standard/professional/enterprise"),
    expires: str = typer.Option(..., "--expires", help="تاريخ الانتهاء YYYY-MM-DD"),
    out: Path = typer.Option(..., "--out", help="مسار ملف الترخيص"),
    licence_id: str = typer.Option("", "--id", help="رقم الترخيص؛ لو فاضي يتولد من الوقت"),
    issued: str = typer.Option("", "--issued", help="تاريخ الإصدار YYYY-MM-DD؛ الافتراضي النهارده"),
    feature: list[str] = typer.Option([], "--feature", help="أعلام إضافية فوق الإصدار"),
    not_before: str = typer.Option("", "--not-before", help="أول يوم يبدأ فيه الترخيص"),
) -> None:
    """Sign a licence a customer installs and uses with no network."""
    from datetime import date as day  # noqa: PLC0415

    from omni.licensing import Edition, LicenceClaims, write_licence  # noqa: PLC0415

    issued_on = day.fromisoformat(issued) if issued else datetime.now(UTC).date()
    claims = LicenceClaims(
        licence_id=licence_id or f"LIC-{datetime.now(UTC):%Y%m%d%H%M%S}",
        holder=holder,
        edition=Edition(edition),
        issued=issued_on,
        expires=day.fromisoformat(expires),
        not_before=day.fromisoformat(not_before) if not_before else None,
        extra_features=tuple(feature),
    )
    written = write_licence(out, claims, key.read_bytes(), key_id=key_id)
    typer.echo(
        json.dumps(
            {
                "wrote": str(written),
                "bytes": written.stat().st_size,
                "licence_id": claims.licence_id,
                "edition": claims.edition.value,
                "expires": claims.expires.isoformat(),
            },
            ensure_ascii=False,
        )
    )


# ---------------------------------------------------------------------------
# Phase 14: a report built from a committed dataset version, every number sourced
# ---------------------------------------------------------------------------

report_app = typer.Typer(add_completion=False, help="تقرير من نسخة بيانات مسجلة")
app.add_typer(report_app, name="report")


@report_app.command("build")
def report_build(  # noqa: PLR0917 - the arguments are the parts of one report
    project: Path = typer.Option(..., "--project", help="جذر المشروع"),
    dataset: str = typer.Option(..., "--dataset", help="رقم/اسم البيانات المسجلة"),
    out: Path = typer.Option(..., "--out", help="مسار ملف التقرير (JSON)"),
    version: int | None = typer.Option(None, "--version", help="رقم النسخة؛ الافتراضي أحدث نسخة"),
    title_ar: str = typer.Option("تقرير بيانات", "--title-ar"),
    title_en: str = typer.Option("Data report", "--title-en"),
    profession: str = typer.Option("محاسب قانوني", "--profession"),
) -> None:
    """Build a report from a dataset version, citing the version's own hash."""
    from omni.reporting.project_report import build_from_version  # noqa: PLC0415

    built = build_from_version(
        project,
        dataset,
        out=out,
        version=version,
        title_ar=title_ar,
        title_en=title_en,
        profession=profession,
    )
    # تعديل صامت على سجل مخزّن ممنوع: أي صف اتصلح هاشه بيتقال هنا بالاسم.
    for dataset_id, number, before, after in built.get("repaired_versions", []):
        typer.echo(
            f"صحّحت سجل النسخة {number} من «{dataset_id}»: كان مسجّل {before[:16]}… "
            f"وبقى {after[:16]}… (بايتات المخزن اتأكدت سليمة قبل التصحيح)",
            err=True,
        )
    typer.echo(json.dumps(built, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------------------
# Phase 14: the headless path, so a script can analyze and draw without a window
# ---------------------------------------------------------------------------

analyze_app = typer.Typer(add_completion=False, help="تحليل بلا واجهة")
chart_app = typer.Typer(add_completion=False, help="رسم بلا واجهة")

app.add_typer(analyze_app, name="analyze")
app.add_typer(chart_app, name="chart")


@analyze_app.command("profile")
def analyze_profile(
    csv_path: Path = typer.Argument(..., help="ملف CSV لتحليله"),
    top: int = typer.Option(5, "--top", help="عدد القيم الأعلى تكرارًا لكل عمود"),
    licence: Path | None = typer.Option(
        None, "--licence", help="ملف ترخيص موقّع لازم يسمح بالتحليل"
    ),
    keys_dir: Path | None = typer.Option(None, "--keys-dir", help="مجلد المفاتيح العامة"),
    revocation: Path | None = typer.Option(
        None, "--revocation", help="قائمة إلغاء موقّعة تمنع ترخيصًا ملغيًا"
    ),
) -> None:
    """Print a profile of every column in a CSV, as JSON."""
    _gate_licence(licence, keys_dir, "profile", revocation)

    import polars as pl  # noqa: PLC0415

    from omni.analysis.profile import profile_frame  # noqa: PLC0415

    frame = pl.read_csv(csv_path)
    profile = profile_frame(frame, top=top)
    typer.echo(json.dumps(profile.to_dict(), ensure_ascii=False, indent=2))


@chart_app.command("render")
def chart_render(  # noqa: PLR0917 - the arguments are the parts of one chart
    csv_path: Path = typer.Argument(..., help="ملف CSV"),
    out: Path = typer.Option(..., "--out", help="مسار الصورة"),
    x: str = typer.Option(..., "--x", help="عمود المحور الأفقي"),
    y: str = typer.Option(..., "--y", help="عمود المحور الرأسي"),
    mark: str = typer.Option("bar", "--mark", help="نوع الرسم"),
    title_ar: str = typer.Option("رسم", "--title-ar"),
    title_en: str = typer.Option("Chart", "--title-en"),
    fmt: str = typer.Option("png", "--format", help="png أو svg"),
    licence: Path | None = typer.Option(None, "--licence", help="ملف ترخيص موقّع لازم يسمح بالرسم"),
    keys_dir: Path | None = typer.Option(None, "--keys-dir", help="مجلد المفاتيح العامة"),
    revocation: Path | None = typer.Option(
        None, "--revocation", help="قائمة إلغاء موقّعة تمنع ترخيصًا ملغيًا"
    ),
) -> None:
    """Draw one chart from a CSV and write it to a file.

    The chart is a normal ``ChartSpec``: the CSV's own digest goes into the spec,
    so the picture can be traced back to the exact bytes it was drawn from.
    """
    _gate_licence(licence, keys_dir, "chart", revocation)

    import polars as pl  # noqa: PLC0415

    from omni.core.ids import sha256_file  # noqa: PLC0415
    from omni.viz.models import Channel, ChartSpec, DataRef, FieldRef, MarkType  # noqa: PLC0415
    from omni.viz.render import render  # noqa: PLC0415

    frame = pl.read_csv(csv_path)
    missing = [name for name in (x, y) if name not in frame.columns]
    if missing:
        raise typer.BadParameter(
            f"الأعمدة مش موجودة: {', '.join(missing)} — الموجود: {', '.join(frame.columns)}"
        )
    digest = sha256_file(csv_path)
    spec = ChartSpec(
        chart_id=f"cli:{csv_path.stem}",
        title_ar=title_ar,
        title_en=title_en,
        mark=MarkType(mark),
        data=DataRef(
            dataset_id=csv_path.name,
            dataset_hash=digest.sha256,
            row_count=frame.height,
            columns=list(frame.columns),
        ),
        encoding={
            Channel.X: FieldRef(field=x, dtype=str(frame.schema[x])),
            Channel.Y: FieldRef(field=y, dtype=str(frame.schema[y])),
        },
        created_at=datetime.now(UTC),
        provenance_node_id="node:cli",
    )
    render(spec, frame, out, fmt=fmt)
    typer.echo(
        json.dumps(
            {
                "wrote": str(out),
                "bytes": Path(out).stat().st_size,
                "chart_id": spec.chart_id,
                "dataset_hash": digest.sha256,
            },
            ensure_ascii=False,
        )
    )


@app.command("ingest")
def ingest_file(
    path: Path = typer.Argument(..., help="جدول: xlsx/xlsm/xlsb/xls/ods/csv/tsv"),
    password: str | None = typer.Option(None, "--password", help="كلمة سر الملف المقفول"),
    max_rows: int | None = typer.Option(None, "--max-rows", help="حد أقصى للصفوف لكل ورقة"),
    as_json: bool = typer.Option(False, "--json", help="مخرجات للقراءة الآلية"),
) -> None:
    """Read one spreadsheet and report what it contains. Nothing is executed or exported."""
    from omni.core.exceptions import OmniError  # noqa: PLC0415
    from omni.ingest import IngestOptions, ingest  # noqa: PLC0415
    from omni.ingest.reports import hidden_content_known  # noqa: PLC0415

    try:
        result = ingest(path, IngestOptions(password=password, max_rows_per_sheet=max_rows))
    except OmniError as exc:
        failure = {
            "ok": False,
            "code": getattr(exc, "code", "OMNI-ING-000"),
            "message": str(exc),
            "context": getattr(exc, "context", {}),
        }
        typer.echo(json.dumps(failure, ensure_ascii=False, indent=2, default=str))
        raise typer.Exit(code=1) from exc

    if not result.tables:
        # The window already told the reader the workbook could not be read; the
        # command said ok=true with zero tables and exit 0, so a script built on
        # it believed the file was read.
        failure = {
            "ok": False,
            "code": "OMNI-ING-011",
            "message": "تعذّر قراءة الملف: مفيش جدول واحد فيه",
            "context": {"path": str(path)},
        }
        typer.echo(json.dumps(failure, ensure_ascii=False, indent=2, default=str))
        raise typer.Exit(code=1)
    payload = {"ok": True, **result.to_dict()}
    if as_json:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
        return
    report = payload["report"]
    typer.echo(f"الملف: {report['source_path']}")
    typer.echo(f"البصمة: {report['source_sha256']}")
    typer.echo(f"النوع: {report['source_format']}  الترميز: {report['encoding']}")
    typer.echo(f"الجداول المكتشفة: {len(payload['tables'])}")
    for table in payload["tables"]:
        typer.echo(
            f"  - {table['name']}: {table['rows']} صفًا، {len(table['columns'])} عمودًا، "
            f"العناوين في الصف {table['header_row']}"
        )
    hidden = report["hidden"]
    probes_known = hidden_content_known(Path(report["source_path"]))
    if probes_known:
        typer.echo(
            "محتوى مخفي: "
            + count_of(len(hidden["hidden_sheets"]), "report.sheets", latin=True)
            + "، "
            + count_of(hidden["hidden_rows"], "report.rows", latin=True)
            + "، "
            + count_of(hidden["hidden_columns"], "report.columns", latin=True)
        )
    else:
        # الصيغة القديمة مش ZIP، فالأصفار دي مش قياس. الصفر الكدّاب في تقرير
        # سلامة أسوأ من «مش معروف»: القارئ بيبني عليه قرار.
        typer.echo(
            "محتوى مخفي: مش معروف — الصيغة القديمة (.xls) مش بتتفحص، افتحها في إكسل أو حوّلها xlsx"
        )
    # نفس القاعدة على الماكرو والروابط: الملف القديم (.xls) حاوية OLE مش ZIP،
    # فـ`macro_report` و`external_links` بيرجعوا «مفيش» من غير ما يفحصوا. طباعة
    # «لا» و«0» على ملف مش متفحص صفر كدّاب، والقارئ بيبني عليه قرار.
    if probes_known:
        typer.echo(f"وحدات ماكرو: {'موجودة' if report['macros']['present'] else 'لا'} (لم تُنفَّذ)")
        typer.echo(f"روابط خارجية: {len(report['external_links'])}")
    else:
        typer.echo("وحدات ماكرو: مش معروف — الصيغة القديمة (.xls) مش بتتفحص (لم تُنفَّذ)")
        typer.echo("روابط خارجية: مش معروف — الصيغة القديمة (.xls) مش بتتفحص")
    typer.echo(f"ملاحظات: {len(report['issues'])}")


if __name__ == "__main__":  # pragma: no cover
    app()


table_app = typer.Typer(add_completion=False, help="جداول كبيرة بلا واجهة")
app.add_typer(table_app, name="table")


@table_app.command("export")
def table_export(
    path: Path = typer.Argument(..., help="جدول: csv/tsv/parquet/xlsx"),
    out: Path = typer.Option(..., "--out", help="ملف xlsx الناتج"),
    writer: str = typer.Option(
        "",
        "--writer",
        help="كاتب xlsx: xlsxwriter (الافتراضي) أو direct (أسرع، اختياري). "
        "لو فاضي يُقرأ من OMNI_XLSX_WRITER",
    ),
    title: str = typer.Option("", "--title", help="عنوان فوق الجدول في الورقة الأولى"),
) -> None:
    """Stream a whole table into an xlsx workbook, in bounded memory, and print what was written."""
    import duckdb  # noqa: PLC0415

    from omni.imports.service import ImportRequest, execute  # noqa: PLC0415
    from omni.reporting.xlsx_stream import ExportError, export_query  # noqa: PLC0415

    with tempfile.TemporaryDirectory(prefix="omni-export-") as scratch:
        connection = duckdb.connect()
        connection.execute("SET threads=1")
        execute(
            ImportRequest(path=path, table_name="exported"),
            connection,
            storage=Path(scratch),
        )
        try:
            result = export_query(
                connection,
                "SELECT * FROM exported",
                out,
                title=title,
                writer=writer or None,
            )
        except ExportError as refusal:
            typer.echo(refusal.message, err=True)
            raise typer.Exit(code=2) from refusal
        finally:
            connection.close()
    typer.echo(json.dumps(result.to_dict(), ensure_ascii=False))
