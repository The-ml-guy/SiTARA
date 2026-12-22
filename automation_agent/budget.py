from contextlib import closing
from datetime import date
import sqlite3

from .config import LEDGER, LIMIT, INPUT_RATE, OUTPUT_RATE


class BudgetExceeded(RuntimeError):
    pass


class Budget:
    """Charge before dispatch. Crashes and unknown usage keep the full reservation."""
    def __init__(self, path=LEDGER, limit=LIMIT):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path, self.limit = path, limit
        with closing(sqlite3.connect(path)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS daily (
                day TEXT PRIMARY KEY, cost INTEGER NOT NULL, inputs INTEGER NOT NULL,
                outputs INTEGER NOT NULL, attempts INTEGER NOT NULL, pending INTEGER NOT NULL)""")

    def reserve(self, inputs, outputs):
        day = date.today().isoformat()
        amount = inputs * INPUT_RATE + outputs * OUTPUT_RATE
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR IGNORE INTO daily VALUES (?,0,0,0,0,0)", (day,))
            updated = db.execute("""UPDATE daily SET cost=cost+?, attempts=attempts+1,
                pending=pending+1 WHERE day=? AND cost+?<=?""", (amount, day, amount, self.limit))
            if not updated.rowcount:
                raise BudgetExceeded("Local daily Vertex budget exhausted")
        return day, amount

    def settle(self, reservation, inputs, outputs):
        day, amount = reservation
        actual = inputs * INPUT_RATE + outputs * OUTPUT_RATE
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""UPDATE daily SET cost=cost+?, inputs=inputs+?, outputs=outputs+?,
                pending=pending-1 WHERE day=?""", (actual-amount, inputs, outputs, day))
        if actual > amount:
            raise BudgetExceeded("Usage exceeded the reserved estimate. Check model limits.")

    def today(self):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT cost,inputs,outputs,attempts,pending FROM daily WHERE day=?",
                             (date.today().isoformat(),)).fetchone() or (0,)*5
        return dict(usd=row[0]/1e9, input_tokens=row[1], output_tokens=row[2],
                    attempts=row[3], unresolved=row[4], limit_usd=self.limit/1e9)
