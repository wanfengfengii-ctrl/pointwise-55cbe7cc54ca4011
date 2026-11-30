import json
from dataclasses import dataclass


REPORT_SCHEMA = '''
CREATE TABLE IF NOT EXISTS frozen_reports (
    report_id TEXT PRIMARY KEY,
    session_id INTEGER NOT NULL UNIQUE REFERENCES open_sessions(session_id),
    snapshot TEXT NOT NULL
);
'''


class ReportNotFound(LookupError):
    pass


@dataclass(frozen=True)
class FrozenReport:
    report_id: str
    session_id: int
    snapshot: dict

    def to_payload(self):
        return self.snapshot


def _decode(row):
    return FrozenReport(row['report_id'], row['session_id'], json.loads(row['snapshot']))


def find_session_report(connection, session_id):
    row = connection.execute(
        'SELECT report_id, session_id, snapshot FROM frozen_reports WHERE session_id = ?',
        (session_id,),
    ).fetchone()
    if row is None:
        return None
    return _decode(row)


def read_report(connection, report_id):
    row = connection.execute(
        'SELECT report_id, session_id, snapshot FROM frozen_reports WHERE report_id = ?',
        (report_id,),
    ).fetchone()
    if row is None:
        raise ReportNotFound(f'unknown report: {report_id}')
    return _decode(row)
