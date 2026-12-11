import pathlib
import time

from botocore.exceptions import ClientError

from common import log
from db import DataApi


def handler(event, context):
    db = DataApi(max_wait_s=30.0)
    statements = [s.strip() for s in pathlib.Path(__file__).with_name("schema.sql").read_text().split(";")]
    statements = [s for s in statements if s and not all(l.startswith("--") or not l.strip() for l in s.splitlines())]

    for stmt in statements:
        for attempt in range(1, 9):
            try:
                db.execute(stmt)
                break
            except ClientError as exc:
                log("db_init_retry", attempt=attempt, error=str(exc)[:200])
                if attempt == 8:
                    raise
                time.sleep(10)
    log("db_init_done", statements=len(statements))
    return {"statements": len(statements)}
