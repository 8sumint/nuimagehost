import sqlite3
import uuid

DATABASE = "theimagehost.db"

con = sqlite3.connect(DATABASE)
cur = con.cursor()

username = input("username: ~")
password = input("unique token: ")

cur.execute("INSERT INTO users VALUES (?, ?, ?)", 
	(str(uuid.uuid4()), username, password))
con.commit()

print("yay!")