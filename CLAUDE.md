# Rules for this repository

Read [SPEC.md](SPEC.md) before working in this repository.
## A fix is not done until the user's real path reaches it

After any fix, ask **"does the path the user actually walks reach this code?"**
If the answer is not obvious, the fix is not done. Write the test from the real
entry point, not from the function you changed.

Two defects in one day came from exactly this:

* `expand_merged` expanded merged cells correctly, but the readers hand empty
  cells back as `""` and not `None`, so the real import path expanded **zero**
  cells. Every unit test passed.
* `ocr_image_paddle` parsed PaddleOCR results with `data.get("rec_boxes") or []`,
  which raises on the `numpy.ndarray` Paddle actually returns, so the fallback
  path had never once run on a page containing text.

## Dead code that passes tests is worse than no code

A function that no production path calls, and that only its own test exercises,
makes the inventory look green while the product cannot do the thing. Either
wire it into the path the user walks, or delete it and record the item as
missing. There is no third option.

## Never make a number up

Every number in a report traces to a command that ran on this tree. Anything
unmeasured is written as unverified, with the reason.

## Building the environment here: clear PYTHONPATH first

`pip` crashes in this sandbox with `PermissionError: '/root'` while looking for
legacy editables, because `/root` sits on `sys.path` through the global
`PYTHONPATH`. Build with:

```bash
env -u PYTHONPATH HOME=/tmp/home python -m venv /tmp/venv-win
env -u PYTHONPATH HOME=/tmp/home /tmp/venv-win/bin/pip install -r packaging/requirements-win-build.txt
```

The pinned versions in that file are the ones the product is built against
(`pymupdf==1.28.2`, `duckdb==1.5.6`). A test that fails on a newer library is
an environment finding, not a defect in the code.

## An empty screen has to say why it is empty

Any `except` that turns an error into an empty view is a false result, and a
false result is worse than an error message. A check that returns nothing
silently is worse than a wrong number: the reader cannot tell it from a real
zero. If a screen cannot fill a table, it says so in words, keeps the exception
where a person can read it, and logs it.
