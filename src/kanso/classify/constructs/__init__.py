"""The shipped construct catalogue: one YAML item and one implementation per construct.

Each module here exposes `CONSTRUCT`, the single instance the catalogue loader binds to
the item that names it. Every runnable construct implements the whole interface — a
forecast's composition and host run refusing, since it places no order — and the rest refuse
every entry point with the seam that would make them runnable.
"""
