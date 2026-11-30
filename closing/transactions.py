import sqlite3
from contextlib import closing, contextmanager


class GalleryDatabase:
    def __init__(self, path):
        self.path = path

    def _connect(self):
        connection = sqlite3.connect(self.path, isolation_level=None, timeout=10.0)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys = ON')
        return connection

    def initialize(self, schemas):
        script = '\n'.join(('BEGIN IMMEDIATE;', *schemas, 'COMMIT;'))
        with closing(self._connect()) as connection:
            connection.executescript(script)

    @contextmanager
    def _transaction(self, begin):
        with closing(self._connect()) as connection:
            connection.execute(begin)
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    def read(self):
        return self._transaction('BEGIN')

    def write(self):
        return self._transaction('BEGIN IMMEDIATE')
