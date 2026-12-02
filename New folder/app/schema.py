SCHEMA_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        username TEXT UNIQUE,
        email TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
        credits INTEGER NOT NULL DEFAULT 10,
        last_checkin_at TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS translations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        type TEXT NOT NULL CHECK (type IN ('translate', 'dubbing', 'extract')),
        status TEXT NOT NULL DEFAULT 'completed' CHECK (status IN ('processing', 'completed', 'failed')),
        name TEXT NOT NULL,
        duration TEXT,
        credits INTEGER NOT NULL DEFAULT 0,
        source_lang TEXT,
        target_lang TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        amount INTEGER NOT NULL CHECK (amount > 0),
        type TEXT NOT NULL CHECK (type IN ('credit', 'debit')),
        status TEXT NOT NULL DEFAULT 'success' CHECK (status IN ('pending', 'success', 'failed')),
        method TEXT NOT NULL DEFAULT 'Bank Transfer',
        reference TEXT UNIQUE,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS password_resets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        token_hash TEXT NOT NULL UNIQUE,
        expires_at TEXT NOT NULL,
        used INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_translations_user ON translations(user_id, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_translations_status ON translations(status)",
    "CREATE INDEX IF NOT EXISTS idx_transactions_user ON transactions(user_id, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_transactions_status ON transactions(status)",
    "CREATE INDEX IF NOT EXISTS idx_password_resets_token ON password_resets(token_hash)",
    """
    CREATE TRIGGER IF NOT EXISTS trg_transactions_insert
    AFTER INSERT ON transactions
    WHEN NEW.status = 'success'
    BEGIN
        UPDATE users
        SET credits = credits + CASE WHEN NEW.type = 'credit' THEN NEW.amount ELSE -NEW.amount END,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = NEW.user_id;
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_transactions_update
    AFTER UPDATE OF status ON transactions
    WHEN NEW.status = 'success' AND OLD.status <> 'success'
    BEGIN
        UPDATE users
        SET credits = credits + CASE WHEN NEW.type = 'credit' THEN NEW.amount ELSE -NEW.amount END,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = NEW.user_id;
    END
    """,
]
