#!/usr/bin/env python
r"""
Make the classical modular form tables hold Eisenstein newforms as well as cusp forms.

Each table ``mf_X_eis`` (for X in TABLES below) is ``mf_X`` with the Eisenstein
rows added and, for some tables, the columns ``is_cuspidal``, ``a0_num``,
``a0_denom`` and ``trace_a0_num``.  This script renames ``mf_X`` to ``mf_X_cusp``
and ``mf_X_eis`` to ``mf_X``, all in one transaction.  It keeps the cusp-only
tables so the swap can be undone (``--revert``).  Drop them with
``db.drop_table`` once the website code that filters on ``is_cuspidal`` is live
and checked.

Run it on a connection with write access, at the same time as the code that
expects the merged tables is deployed.  Without ``--swap`` or ``--revert`` it
only runs the checks.

After the swap, refresh the statistics (``db.mf_newforms.stats.refresh_stats()``
etc.) and run ``eisenstein_stats.py``, which adds the statistics restricted by
``is_cuspidal`` that the CMF statistics page and the front-page counts read.  The
column-description knowls ``columns.mf_X_eis.<col>`` of the new columns should
be copied to ``columns.mf_X.<col>``.
"""
import argparse
import os
import sys

here = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.join(here, "..", ".."))
from lmfdb import db  # noqa: E402
from psycodict.utils import DelayCommit  # noqa: E402
from psycopg2.sql import SQL, Identifier  # noqa: E402

TABLES = ["mf_newforms", "mf_newspaces", "mf_gamma1", "mf_hecke_nf",
          "mf_hecke_cc", "mf_hecke_traces", "mf_hecke_lpolys"]

# Uniqueness constraints that hold on the merged tables.  Cusp forms and Eisenstein
# series share level, weight and character, so the constraints on
# (level, weight[, char_orbit_index[, hecke_orbit]]) only hold together with is_cuspidal.
CONSTRAINTS = {
    "mf_newforms": [["label"], ["hecke_orbit_code"],
                    ["level", "weight", "char_orbit_index", "hecke_orbit", "is_cuspidal"]],
    "mf_newspaces": [["label"], ["level", "weight", "char_orbit_index", "is_cuspidal"],
                     ["level", "weight", "char_orbit_label", "is_cuspidal"]],
    "mf_gamma1": [["label"], ["level", "weight", "is_cuspidal"]],
    "mf_hecke_lpolys": [["hecke_orbit_code", "p"]],
}

def eis_codes_count(table):
    """Rows of ``table + '_eis'`` belonging to Eisenstein newforms."""
    query = SQL("SELECT COUNT(*) FROM {0} t JOIN mf_newforms_eis f ON t.hecke_orbit_code = f.hecke_orbit_code "
                "WHERE NOT f.is_cuspidal").format(Identifier(table + "_eis"))
    return db._execute(query).fetchone()[0]


def check():
    ok = True
    for name in TABLES:
        old, new = db[name], db[name + "_eis"]
        missing = set(old.search_cols) - set(new.search_cols)
        if missing:
            print(f"{name}: columns missing from {name}_eis: {sorted(missing)}")
            ok = False
        n_old, n_new = old.count(), new.count()
        if "is_cuspidal" in new.search_cols:
            n_cusp = new.count({"is_cuspidal": True})
        else:
            n_cusp = n_new - eis_codes_count(name)
        status = "ok" if n_cusp == n_old else "MISMATCH"
        if n_cusp != n_old:
            ok = False
        print(f"{name}: {n_old} rows; {name}_eis: {n_new} rows, of which cuspidal {n_cusp} ({status})")
        if name + "_cusp" in db.tablenames:
            print(f"{name}_cusp already exists")
            ok = False
    return ok


def swap():
    with DelayCommit(db):
        for name in TABLES:
            db.rename_table(name, name + "_cusp")
            db.rename_table(name + "_eis", name)
        for name, constraints in CONSTRAINTS.items():
            for cols in constraints:
                db[name].create_constraint(cols, "unique")
    print("Swapped.  Now refresh the statistics of", ", ".join(TABLES))


def revert():
    with DelayCommit(db):
        for name in TABLES:
            db.rename_table(name, name + "_eis")
            db.rename_table(name + "_cusp", name)
    print("Reverted.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--swap", action="store_true", help="replace mf_X by mf_X_eis")
    group.add_argument("--revert", action="store_true", help="undo --swap")
    args = parser.parse_args()
    if args.revert:
        revert()
    elif check() and args.swap:
        swap()
