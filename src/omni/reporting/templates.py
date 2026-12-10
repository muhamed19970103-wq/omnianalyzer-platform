"""Report skeletons per profession, so a report starts from its reader's questions.

A template declares section headings in both languages; it never declares a
number. Numbers come from the engine, with their sources, at build time.
"""

from __future__ import annotations

from dataclasses import dataclass

from omni.plugins import extensions
from omni.plugins.manifest import PluginKind, PluginManifest
from omni.plugins.sandbox import PluginFailure

__all__ = [
    "BLOCK_PLANS",
    "PROFESSIONS",
    "Template",
    "blocks_for",
    "get",
    "plugin_templates",
    "sections_for",
]


@dataclass(frozen=True)
class Template:
    """One profession's section plan."""

    profession: str
    title_ar: str
    title_en: str
    sections_ar: tuple[str, ...]
    sections_en: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        """Canonical, JSON-safe form."""
        return {
            "profession": self.profession,
            "title_ar": self.title_ar,
            "title_en": self.title_en,
            "sections_ar": list(self.sections_ar),
            "sections_en": list(self.sections_en),
        }


#: The shipped templates, in a fixed order.
PROFESSIONS: tuple[Template, ...] = (
    Template(
        profession="accountant",
        title_ar="تقرير محاسبي",
        title_en="Accounting report",
        sections_ar=(
            "الملخص التنفيذي",
            "الأرقام ومصادرها",
            "الملاحظات والاستثناءات",
            "مطابقة ض.ق.م",
            "ملحق الأدلة",
        ),
        sections_en=(
            "Executive summary",
            "Figures and their sources",
            "Notes and exceptions",
            "VAT reconciliation",
            "Evidence appendix",
        ),
    ),
    Template(
        profession="engineer",
        title_ar="تقرير هندسي",
        title_en="Engineering report",
        sections_ar=("الملخص", "القياسات والتحويلات", "ملحق الأدلة"),
        sections_en=("Summary", "Measurements and conversions", "Evidence appendix"),
    ),
    Template(
        profession="analyst",
        title_ar="تقرير تحليلي",
        title_en="Analytical report",
        sections_ar=("السؤال والمنهج", "الأرقام ومصادرها", "القيود", "ملحق الأدلة"),
        sections_en=(
            "Question and method",
            "Figures and their sources",
            "Limitations",
            "Evidence appendix",
        ),
    ),
    Template(
        profession="audit",
        title_ar="تقرير مراجعة",
        title_en="Audit report",
        sections_ar=(
            "نطاق المراجعة وأساسها",
            "الأرقام ومصادرها",
            "الملاحظات والاستثناءات",
            "ملحق الأدلة",
        ),
        sections_en=(
            "Scope and basis",
            "Figures and their sources",
            "Findings and exceptions",
            "Evidence appendix",
        ),
    ),
    Template(
        profession="tax",
        title_ar="تقرير ضريبي",
        title_en="Tax report",
        sections_ar=("نطاق الإقرار", "الأرقام كما وردت", "مطابقة ض.ق.م", "ملحق الأدلة"),
        sections_en=(
            "Return scope",
            "Figures as filed",
            "VAT reconciliation",
            "Evidence appendix",
        ),
    ),
    Template(
        profession="business",
        title_ar="تقرير إداري",
        title_en="Management report",
        sections_ar=("السؤال والمنهج", "المؤشرات", "الملاحظات", "ملحق الأدلة"),
        sections_en=("Question and method", "Indicators", "Notes", "Evidence appendix"),
    ),
)

#: Which blocks each profession's report carries, in the order of its headings.
#:
#: The template is not one shape with another title on it: an audit report does
#: not carry the tax reconciliation, a tax report does not carry audit findings,
#: and an engineering report carries neither. Each key is a block
#: ``build_from_table`` can produce; a block that has nothing to say is dropped
#: whole rather than printed as an empty section.
BLOCK_PLANS: dict[str, tuple[str, ...]] = {
    "accountant": ("identity", "figures", "findings", "vat", "evidence"),
    "engineer": ("identity", "figures", "evidence"),
    "analyst": ("identity", "figures", "findings", "evidence"),
    "audit": ("identity", "figures", "findings", "evidence"),
    "tax": ("identity", "figures", "vat", "evidence"),
    "business": ("identity", "figures", "findings", "evidence"),
}

#: What a template this build does not ship carries: everything, then trimmed.
DEFAULT_PLAN: tuple[str, ...] = ("identity", "figures", "findings", "vat", "evidence")


def blocks_for(profession: str, headings: int | None = None) -> tuple[str, ...]:
    """The block keys one profession's report carries, trimmed to its headings.

    A plugin template arrives with its own headings and no plan of its own, so
    the default plan is shortened to fit - from the middle, never losing the
    identity, the figures or the evidence appendix, which are what every report
    has to have.
    """
    plan = BLOCK_PLANS.get(profession, DEFAULT_PLAN)
    if headings is None or len(plan) <= headings:
        return plan
    if headings < 1:
        return ()
    head = tuple(key for key in plan if key in {"identity", "figures"})[:headings]
    tail = tuple(key for key in plan if key not in {"identity", "figures"})
    room = headings - len(head)
    return (*head, *tail[-room:]) if room else head


_BY_PROFESSION = {template.profession: template for template in PROFESSIONS}


_PLUGIN_CACHE: dict[str, Template] = {}


def report_template_plugins() -> tuple[PluginManifest, ...]:
    """The report-template plugins this build has loaded, by id."""
    registry = extensions.active_registry()
    if registry is None:
        return ()
    return registry.of_kind(PluginKind.REPORT_TEMPLATE)


def plugin_templates() -> dict[str, Template]:
    """Every loaded plugin template by profession, each read once.

    A plugin that fails is left out rather than stopping the list: the report
    builder still offers the professions that work, and the failure is reported
    when that plugin is called by name.
    """
    plugins = report_template_plugins()
    loaded = {manifest.plugin_id for manifest in plugins}
    for stale in [key for key in _PLUGIN_CACHE if key not in loaded]:
        del _PLUGIN_CACHE[stale]
    found: dict[str, Template] = {}
    for manifest in plugins:
        cached = _PLUGIN_CACHE.get(manifest.plugin_id)
        if cached is None:
            try:
                answer = extensions.call_report_template(manifest.plugin_id)
            except PluginFailure:
                continue
            cached = Template(
                profession=answer.profession,
                title_ar=answer.title_ar,
                title_en=answer.title_en,
                sections_ar=answer.sections_ar,
                sections_en=answer.sections_en,
            )
            _PLUGIN_CACHE[manifest.plugin_id] = cached
        found[cached.profession] = cached
    return found


def get(profession: str) -> Template:
    """One template by profession, refusing an unknown one.

    A profession this build does not ship may still exist as a plugin template,
    so the built-in table is asked first and the loaded plugins second.
    """
    template = _BY_PROFESSION.get(profession)
    if template is not None:
        return template
    from_plugins = plugin_templates()
    found = from_plugins.get(profession)
    if found is not None:
        return found
    raise KeyError(
        f"unknown profession {profession!r}; known: {sorted({*_BY_PROFESSION, *from_plugins})}"
    )


def sections_for(profession: str, lang: str = "ar") -> tuple[str, ...]:
    """The headings a report of this profession carries, in one language."""
    template = get(profession)
    if lang == "ar":
        return template.sections_ar
    if lang == "en":
        return template.sections_en
    raise KeyError(f"lang must be 'ar' or 'en', not {lang!r}")
