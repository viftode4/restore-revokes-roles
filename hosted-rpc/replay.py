"""Run Tryton's actual account engine against disposable EUR ledger entries."""
import datetime
import json
import os
from pathlib import Path
import select
import signal
import sqlite3
import subprocess
import sys
import tempfile
from decimal import Decimal
from importlib.metadata import version

DAY = datetime.date(2026, 12, 12)
PARTS = {"A": 40, "B": 60, "C": 100, "D": 100, "P": -100, "U": 113, "Q": -113}


def setup():
    from proteus import Model, Wizard
    from proteus.config import set_trytond
    from trytond.modules.account.tests.tools import (
        create_chart, create_fiscalyear, get_accounts,
    )
    from trytond.modules.company.tests.tools import create_company
    from trytond.tests.test_tryton import activate_module

    activate_module("account")
    set_trytond(os.environ["DB_NAME"])
    create_company(currency="EUR")
    create_chart()
    year = create_fiscalyear(today=DAY)
    year.save()
    year.click("create_period")
    period = next(p for p in year.periods if p.start_date <= DAY <= p.end_date)
    accounts = get_accounts()
    Party = Model.get("party.party")
    party = Party(name="Fictional Receivables Customer")
    party.save()
    Journal = Model.get("account.journal")
    Move = Model.get("account.move")
    journals = {j.code: j for j in Journal.find([("code", "in", ["REV", "CASH"])])}
    references = {}
    for label, amount in PARTS.items():
        move = Move(period=period, date=DAY, description=label)
        move.journal = journals["REV" if amount > 0 else "CASH"]
        line = move.lines.new(account=accounts["receivable"], party=party)
        counter = move.lines.new(account=accounts["revenue" if amount > 0 else "cash"])
        line.debit, line.credit = Decimal(max(amount, 0)), Decimal(max(-amount, 0))
        counter.debit, counter.credit = line.credit, line.debit
        move.save()
        move.click("post")
        line, = [l for l in move.lines if l.account == accounts["receivable"]]
        references[label] = line.id
    Line = Model.get("account.move.line")
    for labels in ("ABP", "UQ"):
        Wizard("account.move.reconcile_lines", [Line(references[x]) for x in labels])
    with sqlite3.connect(database_path()) as db:
        db.execute("CREATE TABLE rehearsal_owner (version INTEGER NOT NULL, approved TEXT)")
        db.execute("INSERT INTO rehearsal_owner VALUES (1, 'C')")
        db.execute(
            "CREATE TABLE rehearsal_effect (operation TEXT PRIMARY KEY, allocation INTEGER NOT NULL,"
            " allocation_number TEXT NOT NULL)")
    print(json.dumps(references))


def database_path():
    return Path(os.environ["TRYTOND_DATABASE__PATH"]) / (os.environ["DB_NAME"] + ".sqlite")


def die():
    os.kill(os.getpid(), signal.SIGKILL)


def worker(action, refs, original):
    from trytond.pool import Pool
    from trytond.transaction import Transaction

    database = os.environ["DB_NAME"]
    pool = Pool(database)
    pool.init()
    Line = pool.get("account.move.line")
    Unreconcile = pool.get("account.move.unreconcile_lines", type="wizard")
    with Transaction().start(database, 1, context={"language": "en"}) as txn:
        cursor = txn.connection.cursor()
        if action.startswith("atomic") and not txn.connection.in_transaction:
            cursor.execute("BEGIN IMMEDIATE")
        payment = Line(refs["P"])
        current = payment.reconciliation
        current_version = (current.id, current.number) if current else None
        native_members = {line.id for line in current.lines} if current else set()
        if action.startswith("atomic"):
            cursor.execute("SELECT version, approved FROM rehearsal_owner")
            authority = cursor.fetchone()
            if authority != (1, "C"):
                print("owner-control-changed")
                return
            intended = {refs["P"], refs["C"]}
            cursor.execute(
                "SELECT allocation, allocation_number FROM rehearsal_effect "
                "WHERE operation = 'owner-1'")
            prior = cursor.fetchone()
            if prior:
                outcome = "recovered-from-provider" if (
                    current_version == prior and native_members == intended
                ) else "provider-allocation-changed"
                print(outcome)
                return
            expected = {refs[label] for label in "ABP"}
            if current_version != original or native_members != expected:
                print("provider-allocation-changed")
                return
            if action == "atomic-race":
                print("authority-checked", flush=True)
                assert sys.stdin.readline().strip() == "continue"
            Unreconcile.make_unreconciliation([payment])
            correction, = Line.reconcile([payment, Line(refs["C"])])
            cursor.execute("INSERT INTO rehearsal_effect VALUES ('owner-1', ?, ?)",
                           (correction.id, correction.number))
            if action == "atomic-kill-before":
                die()
            txn.commit()
            if action == "atomic-kill-after":
                die()
            print("committed")
        elif action == "split-kill-after":
            Unreconcile.make_unreconciliation([payment])
            txn.commit()
            die()
        elif action in {"native-C", "native-D"}:
            Unreconcile.make_unreconciliation([payment])
            Line.reconcile([payment, Line(refs[action[-1]])])
            print("committed")
        elif action == "stop":
            txn.connection.cursor().execute("UPDATE rehearsal_owner SET version=2, approved=NULL")
            print("stopped")
        else:
            raise ValueError(action)


def read(path, refs):
    # Independent provider readback with no Tryton ORM or adapter state.
    with sqlite3.connect(path) as db:
        rows = {line_id: row for line_id, *row in db.execute(
            "SELECT l.id, l.reconciliation, m.id, m.state, l.debit, l.credit "
            "FROM account_move_line l JOIN account_move m ON m.id=l.move")}
        versions = dict(db.execute("SELECT id, number FROM account_move_reconciliation"))
    journal = {tag: rows[line_id][1:] for tag, line_id in refs.items()}
    for tag, (_, state, debit, credit) in journal.items():
        assert state == "posted"
        assert amount(debit) - amount(credit) == PARTS[tag]
    payment = rows[refs["P"]][0]
    unrelated = rows[refs["Q"]][0]
    assert unrelated is not None
    groups = {
        tag: None if rows[line_id][0] is None else sorted(
            name for name, other_id in refs.items()
            if rows[other_id][0] == rows[line_id][0])
        for tag, line_id in refs.items()
    }
    assert groups["Q"] == ["Q", "U"]
    for group in groups.values():
        if group is not None:
            assert sum(PARTS[tag] for tag in group) == 0
    payment_version = (payment, versions[payment]) if payment is not None else None
    return journal, payment_version, (unrelated, versions[unrelated]), groups["P"] or []


def amount(value):
    return Decimal(value.decode() if isinstance(value, bytes) else str(value))


def race(command, env, path):
    with subprocess.Popen(command, env=env, text=True, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as writer:
        try:
            ready, _, _ = select.select([writer.stdout], [], [], 30)
            assert ready and writer.stdout.readline().strip() == "authority-checked"
            with sqlite3.connect(path, timeout=0.1) as buyer:
                try:
                    buyer.execute("UPDATE rehearsal_owner SET version=2, approved=NULL")
                except sqlite3.OperationalError as exc:
                    assert str(exc) == "database is locked"
                else:
                    raise AssertionError("owner write interleaved after the fenced read")
            stdout, _ = writer.communicate("continue\n", timeout=30)
            assert writer.returncode == 0
            return stdout.strip()
        finally:
            if writer.poll() is None:
                writer.kill()


def run(root):
    env = os.environ | {
        "TRYTOND_DATABASE_URI": "sqlite://",
        "TRYTOND_DATABASE__PATH": str(root),
        "DB_NAME": "seed",
    }
    cmd = [sys.executable, __file__]
    setup_result = subprocess.run(cmd + ["setup"], env=env, text=True, stdout=subprocess.PIPE,
                                  check=True)
    refs = json.loads(setup_result.stdout.splitlines()[-1])
    seed = root / "seed.sqlite"
    ledger, original, unaffected, original_group = read(seed, refs)
    assert original_group == ["A", "B", "P"]

    cases = {
        "split_stop": [
            ("split-kill-after", "SIGKILL", []),
            ("stop", "stopped", []),
            ("atomic", "owner-control-changed", []),
        ],
        "native_control_overwrites_owner": [
            ("native-D", "committed", ["D", "P"]),
            ("native-C", "committed", ["C", "P"]),
        ],
        "guarded_blocks_stale_correction": [
            ("native-D", "committed", ["D", "P"]),
            ("atomic", "provider-allocation-changed", ["D", "P"]),
        ],
        "guarded_distinguishes_independent_matching_edit": [
            ("native-C", "committed", ["C", "P"]),
            ("atomic", "provider-allocation-changed", ["C", "P"]),
        ],
        "guarded_distinguishes_recreated_matching_allocation": [
            ("atomic", "committed", ["C", "P"]),
            ("native-D", "committed", ["D", "P"]),
            ("native-C", "committed", ["C", "P"]),
            ("atomic", "provider-allocation-changed", ["C", "P"]),
        ],
        "guarded_crash_before_commit": [
            ("atomic-kill-before", "SIGKILL", ["A", "B", "P"]),
            ("atomic", "committed", ["C", "P"]),
        ],
        "guarded_crash_after_commit": [
            ("atomic-kill-after", "SIGKILL", ["C", "P"]),
            ("atomic", "recovered-from-provider", ["C", "P"]),
        ],
        "guarded_stop_after_precommit_crash": [
            ("atomic-kill-before", "SIGKILL", ["A", "B", "P"]),
            ("stop", "stopped", ["A", "B", "P"]),
            ("atomic", "owner-control-changed", ["A", "B", "P"]),
        ],
        "guarded_owner_stop_racing_correction": [
            ("atomic-race", "committed", ["C", "P"]),
            ("stop", "stopped", ["C", "P"]),
            ("atomic", "owner-control-changed", ["C", "P"]),
        ],
    }
    receipt = {}
    for case, steps in cases.items():
        path = root / (case + ".sqlite")
        with sqlite3.connect(seed) as source, sqlite3.connect(path) as copy:
            source.backup(copy)
        seen = []
        previous = original
        for action, expected_outcome, expected_group in steps:
            command = cmd + ["worker", action, json.dumps(refs), json.dumps(original)]
            worker_env = env | {"DB_NAME": case}
            if action == "atomic-race":
                outcome = race(command, worker_env, path)
            else:
                result = subprocess.run(command, env=worker_env, text=True, stdout=subprocess.PIPE)
                if result.returncode == -signal.SIGKILL:
                    outcome = "SIGKILL"
                else:
                    result.check_returncode()
                    outcome = result.stdout.strip()
            actual_ledger, current, other, group = read(path, refs)
            assert actual_ledger == ledger
            assert other == unaffected
            assert outcome == expected_outcome, (case, action, outcome)
            assert group == expected_group, (case, action, group)
            if outcome in {"recovered-from-provider", "provider-allocation-changed",
                           "owner-control-changed", "stopped"}:
                assert current == previous
            evidence = {"step": action, "outcome": outcome, "payment_group": group,
                        "reconciliation_version": current, "unaffected_version": other}
            if action == "atomic-race":
                evidence["concurrent_owner_write"] = "locked-until-correction-commits"
            seen.append(evidence)
            previous = current
        receipt[case] = seen
    print(json.dumps({
        "engine": {"trytond": version("trytond"), "account": version("trytond-account")},
        "currency": "EUR",
        "payment": -PARTS["P"],
        "unaffected_payment": -PARTS["Q"],
        "posted_move_ids": {tag: attrs[0] for tag, attrs in ledger.items()},
        "cases": receipt,
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    if len(sys.argv) == 1:
        with tempfile.TemporaryDirectory(prefix="accounts-tryton-") as workdir:
            run(Path(workdir))
    elif sys.argv[1] == "setup":
        setup()
    elif sys.argv[1] == "worker":
        worker(sys.argv[2], json.loads(sys.argv[3]), tuple(json.loads(sys.argv[4])))
    else:
        sys.exit("unknown command")
