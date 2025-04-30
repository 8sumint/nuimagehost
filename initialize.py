import sqlite3

DATABASE = "theimagehost.db"

def get_current_migration(con):
    cur = con.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS _migrations(id PRIMARY KEY)")
    cur.execute("SELECT id FROM _migrations ORDER BY id DESC")
    current_migration = cur.fetchone()
    return current_migration[0] if current_migration else None

def apply(con):
    current_migration = get_current_migration(con)
    cur = con.cursor()
    if not current_migration:
        # check if we're upgrading a pre-migration db
        cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='images'")
        if cur.fetchone():
            print("pre-migration db detected, skipping initial migration")
        else:
            print("applying migration 1 (initial)")
            cur.execute("CREATE TABLE images(id PRIMARY KEY, filename UNIQUE NOT NULL, kind NOT NULL, owner NOT NULL, date_uploaded NOT NULL, data BLOB NOT NULL);")
            cur.execute("CREATE TABLE thumbs(id PRIMARY KEY, kind NOT NULL, owner NOT NULL, data BLOB NOT NULL);")
            cur.execute("CREATE TABLE tags(id PRIMARY KEY, owner, name NOT NULL, color, public)")
            cur.execute("CREATE TABLE imagetags(image NOT NULL, tag NOT NULL)")
            cur.execute("CREATE TABLE users(id PRIMARY KEY, name, token);")
            cur.execute("CREATE TABLE sessions(session, owner, date_created);")
        
            cur.execute("INSERT INTO tags VALUES (?, ?, ?, ?, ?)", ("public", None, "public", None, True))

        cur.execute("INSERT INTO _migrations VALUES (1)")

    elif current_migration == 1:
        print("applying migration 2 (add hit count)")
        cur.execute("ALTER TABLE images ADD COLUMN hits NOT NULL DEFAULT 0")

        cur.execute("INSERT INTO _migrations VALUES (2)")

    else:
        return False

    con.commit()
    return True

if __name__ == "__main__":
    con = sqlite3.connect(DATABASE)
    
    initial_migration = get_current_migration(con)
    print("initial migration:", initial_migration)

    any_apply = True
    while any_apply:
        any_apply = apply(con)

    print("no more migrations apply")
