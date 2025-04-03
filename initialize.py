import sqlite3

DATABASE = "theimagehost.db"

con = sqlite3.connect(DATABASE)

cur = con.cursor()
cur.execute("CREATE TABLE images(id PRIMARY KEY, filename UNIQUE NOT NULL, kind NOT NULL, owner NOT NULL, date_uploaded NOT NULL, data BLOB NOT NULL);")
cur.execute("CREATE TABLE thumbs(id PRIMARY KEY, kind NOT NULL, owner NOT NULL, data BLOB NOT NULL);")
cur.execute("CREATE TABLE tags(id PRIMARY KEY, owner, name NOT NULL, color, public)")
cur.execute("CREATE TABLE imagetags(image NOT NULL, tag NOT NULL)")
cur.execute("CREATE TABLE users(id PRIMARY KEY, name, token);")
cur.execute("CREATE TABLE sessions(session, owner, date_created);")

cur.execute("INSERT INTO tags VALUES (?, ?, ?, ?, ?)", ("public", None, "public", None, True))

con.commit()
