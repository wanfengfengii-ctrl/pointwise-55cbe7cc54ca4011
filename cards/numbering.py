CARD_COUNTER_SCHEMA = '''
CREATE TABLE IF NOT EXISTS card_numbers (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    last_number INTEGER NOT NULL CHECK (last_number >= 0)
);
INSERT OR IGNORE INTO card_numbers (singleton, last_number) VALUES (1, 0);
'''


def format_card_number(number):
    return f'C{number:06d}'


def allocate_card_number(connection):
    connection.execute(
        'UPDATE card_numbers SET last_number = last_number + 1 WHERE singleton = 1',
    )
    row = connection.execute(
        'SELECT last_number FROM card_numbers WHERE singleton = 1',
    ).fetchone()
    return row['last_number'], format_card_number(row['last_number'])
