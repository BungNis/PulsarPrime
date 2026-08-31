"""Echo Protocol V8 — engine package.

Structural split of the former monolithic web/app.py (File-Structure Reorg F1). Modules are extracted
leaf-first; web/app.py re-imports their public names so existing `import web.app` call sites and the
test net keep working unchanged (no behaviour change — pure relocation).
"""
