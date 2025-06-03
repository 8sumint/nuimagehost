from flask import Flask, Response, g, render_template, request, make_response, redirect, url_for
import sqlite3
from functools import wraps
import uuid
import datetime
from PIL import ImageOps, Image as PILImage
from PIL import GifImagePlugin
from dataclasses import dataclass
import io
import pyrfc6266
import hashlib
import sys

import util

app = Flask(__name__)
app.url_map.strict_slashes = False

DATABASE = "theimagehost.db"
SUPPORTED_IMAGE_TYPES = ["image/" + t for t in ["png", "apng", "jpeg", "bmp", "gif", "heic", "jxl", "tiff", "webp"]]

def get_db():
    db = getattr(g, "_database", None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
    return db

# check required migration
def check_migration():
    required = 2

    from initialize import get_current_migration
    con = sqlite3.connect(DATABASE)
    current = get_current_migration(con)
    if current != required:
        print(f"fatal: database has migration {current} but we require {required}")
        sys.exit(1)
    else:
        print(f"migrations ok ({current})")
check_migration()

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, "_database", None)
    if db is not None:
        db.close()
        
@app.template_filter()
def format_datetime(value, format="full"):
    if format == "full":
        format="%Y-%m-%d %H:%M:%S"
    elif format == "safe":
        format="%Y-%m-%d_%H-%M-%S"
    elif format == "short":
        format="%Y-%m-%d"
    return value.strftime(format)

def safe_string(v: str):
    v = v.replace("/", "_")
    v = v.replace("\\", "_")
    v = v.replace("~", "-")
    v = v.replace(":", "-")
    v = v.replace("<", "_")
    v = v.replace(">", "_")
    v = v.replace("\"", "'")
    v = v.replace("|", "_")
    v = v.replace("?", "!")
    v = v.replace("*", ".")
    return v

def rowdate(date):
    try:
        timestamp = datetime.datetime.strptime(date, '%Y-%m-%d %H:%M:%S.%f')
    except ValueError:
        timestamp = datetime.datetime.strptime(date, '%Y-%m-%d %H:%M:%S')
    return timestamp.replace(tzinfo=datetime.timezone.utc)

def get_sessions():
    cur = get_db().cursor()
    sessions = cur.execute("SELECT session, owner, date_created FROM sessions").fetchall()
    return sessions

def request_session():
    auth = request.headers.get("Authorization")
    if auth:
        auth = auth.split()[-1]
    the = auth or request.cookies.get("session") #or request.headers.get("Soju-Username")
    return the

def hashed(s):
    if not s:
        return None
    return hashlib.sha256(s.encode(encoding="UTF-8")).hexdigest()

def session_user(session=None):
    sessions = get_sessions()
    session = session if session else request_session()
    maybe = next((s for s in sessions if s[0] == session or s[0] == hashed(session)), None)
    if maybe:
        return maybe[1]

def new_session(user, custom=None):
    session = custom if custom else str(uuid.uuid4())
    now = datetime.datetime.now()
    con = get_db()
    con.execute("INSERT INTO sessions VALUES (?, ?, ?)", (session, user, now))
    con.commit()
    return session

def end_session(session):
    con = get_db()
    con.execute("DELETE FROM sessions WHERE session = ?", (session,))
    con.commit()
    
def list_user_sessions(user):
    sessions = get_sessions()
    return [[s[0], rowdate(s[2])] for s in sessions if s[1] == user]
    
username_cache = {}
def username(user):
    maybe = username_cache.get(user)
    if maybe:
        return maybe
    cur = get_db().cursor()
    cur.execute("SELECT name FROM users WHERE id = ?", (user,))
    name = cur.fetchone()
    if name:
        username_cache[user] = name[0]
        return name[0]
    
@dataclass
class Tag:
    id: str
    owner: str
    owner_name: str
    name: str
    color: str
    public: bool
        
@dataclass
class ImageInfo:
    id: str
    filename: str
    kind: str
    owner: str
    owner_name: str
    date_uploaded: datetime.datetime
    size: str
    tags: list[Tag]
    public: bool
    hits: int
    
def row2tag(row):
    if not row:
        return None
    id, owner, name, color, public = row
    owner_name = username(owner)
    return Tag(id, owner, owner_name, name, color, public)

def get_public_tags():
    cur = get_db().cursor()
    cur.execute("SELECT id, owner, name, color, public FROM tags WHERE public = 1")
    rows = cur.fetchall()
    tags = [row2tag(row) for row in rows]
    return [tag for tag in tags if tag.owner]

def get_global_tags():
    cur = get_db().cursor()
    cur.execute("SELECT id, owner, name, color, public FROM tags WHERE public = 1 AND owner IS null")
    rows = cur.fetchall()
    return [row2tag(row) for row in rows]

def get_user_tags(user):
    cur = get_db().cursor()
    cur.execute("SELECT id, owner, name, color, public FROM tags WHERE owner = ?", (user,))
    rows = cur.fetchall()
    return [row2tag(row) for row in rows]
   
def get_user_public_tags(user):
    cur = get_db().cursor()
    cur.execute("SELECT id, owner, name, color, public FROM tags WHERE owner = ? AND public = 1", (user,))
    rows = cur.fetchall()
    return [row2tag(row) for row in rows]
    
def get_image_tags(image_id):
    cur = get_db().cursor()
    cur.execute("SELECT id, owner, name, color, public FROM imagetags \
        LEFT JOIN tags ON tags.id = imagetags.tag WHERE imagetags.image = ?", (image_id,))
    rows = cur.fetchall()
    return [row2tag(row) for row in rows]

def get_tag(tag_id):
    cur = get_db().cursor()
    cur.execute("SELECT id, owner, name, color, public FROM tags WHERE id = ?", (tag_id,))
    row = cur.fetchone()
    return row2tag(row)

def find_tag(user, tag):
    cur = get_db().cursor()
    cur.execute("SELECT tags.id FROM tags LEFT JOIN users ON users.id = tags.owner \
        WHERE (owner = $0 OR users.name = $0) AND (tags.id = $1 OR tags.name = $1)", (user, tag,))
    tag_id = cur.fetchone()
    if tag_id:
        return tag_id[0]

def tag_image(image_id, tag_id):
    con = get_db()
    #TODO: pls validate
    con.execute("INSERT INTO imagetags VALUES (?, ?)", (image_id, tag_id,))
    con.commit()
    
def untag_image(image_id, tag_id):
    con = get_db()
    con.execute("DELETE FROM imagetags WHERE image = ? AND tag = ?", (image_id, tag_id,))
    con.commit()

def delete_image(image_id):
    con = get_db()
    con.execute("DELETE FROM images WHERE id = ?", (image_id,))
    con.execute("DELETE FROM thumbs WHERE id = ?", (image_id,))
    con.execute("DELETE FROM imagetags WHERE image = ?", (image_id,))
    con.commit()
    
def delete_tag(tag_id):
    con = get_db()
    con.execute("DELETE FROM tags WHERE id = ?", (tag_id,))
    con.execute("DELETE FROM imagetags WHERE tag = ?", (tag_id,))
    con.commit()
    
def create_tag(name, owner, public, color=None):
    con = get_db()
    tag_id = str(uuid.uuid4())
    con.execute("INSERT INTO tags VALUES (?, ?, ?, ?, ?)", (tag_id, owner, name, color, public,))
    con.commit()
    return tag_id

def update_tag(tag_id, name, public, color=None):
    con = get_db()
    con.execute("UPDATE tags SET name=?, public=?, color=? WHERE id = ?", (name, public, color, tag_id,))
    con.commit()

def row2image(row):
    id, filename, kind, owner, date_uploaded, size, hits = row
    size=util.HumanBytes.format(size)
    date_uploaded = rowdate(date_uploaded)

    tags = get_image_tags(id)
    public = any(t.public for t in tags)
    owner_name = username(owner)
    return ImageInfo(id, filename, kind, owner, owner_name, date_uploaded, size, tags, public, hits)

def get_image_info(image_id):
    cur = get_db().cursor()
    cur.execute("SELECT id, filename, kind, owner, date_uploaded, length(data), hits FROM images WHERE id = ?", (image_id,))
    row = cur.fetchone()
    if row:
        return row2image(row)
    
def get_image_owner(image_id):
    cur = get_db().cursor()
    cur.execute("SELECT owner FROM images WHERE id = ?", (image_id,))
    row = cur.fetchone()
    if row:
        return row[0]
    
def get_tag_owner(tag_id):
    cur = get_db().cursor()
    cur.execute("SELECT owner FROM tags WHERE id = ?", (tag_id,))
    row = cur.fetchone()
    if row:
        return row[0]
    
def sort_builder(sort):
    if sort == "new":
        return " ORDER BY images.date_uploaded DESC, images.filename ASC "
    elif sort == "old":
        return " ORDER BY images.date_uploaded ASC, images.filename ASC "
    elif sort == "lex":
        return " ORDER BY images.filename ASC "
    elif sort == "invlex":
        return " ORDER BY images.filename DESC "
    else:
        return ""
    
def get_user_images(user, sort):
    cur = get_db().cursor()
    cur.execute("SELECT id, filename, kind, owner, date_uploaded, length(data), hits \
        FROM images WHERE owner = ?" + sort_builder(sort), (user,))
    rows = cur.fetchall()
    return [row2image(row) for row in rows]

def get_tag_images(tag_id, sort):
    cur = get_db().cursor()
    cur.execute("SELECT images.id, filename, kind, images.owner, date_uploaded, length(data), hits FROM imagetags \
        LEFT JOIN images ON images.id = imagetags.image \
        WHERE imagetags.tag = ? GROUP BY images.id" + sort_builder(sort), (tag_id,))
    rows = cur.fetchall()
    return [row2image(row) for row in rows]
    
def get_public_images(sort):
    cur = get_db().cursor()
    cur.execute("SELECT images.id, filename, kind, images.owner, date_uploaded, length(data), hits FROM imagetags \
        LEFT JOIN images ON images.id = imagetags.image \
        LEFT JOIN tags ON tags.id = imagetags.tag \
        WHERE tags.public = 1 GROUP BY images.id" + sort_builder(sort))
    rows = cur.fetchall()
    return [row2image(row) for row in rows]

def get_user_visible_images(user, sort):
    cur = get_db().cursor()
    cur.execute("SELECT images.id, filename, kind, images.owner, date_uploaded, length(data), hits FROM images \
        LEFT JOIN imagetags ON images.id = imagetags.image \
        LEFT JOIN tags ON tags.id = imagetags.tag \
        WHERE tags.public = 1 OR images.owner = ? GROUP BY images.id" + sort_builder(sort), (user,))
    rows = cur.fetchall()
    return [row2image(row) for row in rows]

def get_user_public_images(user, sort):
    cur = get_db().cursor()
    cur.execute("SELECT images.id, filename, kind, images.owner, date_uploaded, length(data), hits FROM images \
        LEFT JOIN imagetags ON images.id = imagetags.image \
        LEFT JOIN tags ON tags.id = imagetags.tag \
        WHERE tags.public = 1 AND images.owner = ? GROUP BY images.id" + sort_builder(sort), (user,))
    rows = cur.fetchall()
    return [row2image(row) for row in rows]

def generate_thumb(image_id):
    thumb_size = 100

    con = get_db()
    cur = con.cursor()
    cur.execute("SELECT kind, owner, data FROM images WHERE id = ?", (image_id,))
    row = cur.fetchone()
    
    if not row:
        return
    
    kind, owner, data = row
    
    size = len(data)
    data = io.BytesIO(data)
    output = io.BytesIO()
    
    gif = False
    with PILImage.open(data) as im:
        if getattr(im, "is_animated", False) and size <= 200000:
            gif = True
            output = data
        else:
            im.thumbnail((thumb_size, thumb_size))
            im.save(output, "webp")
            
    con.execute("INSERT OR REPLACE INTO thumbs VALUES (?, ?, ?, ?)", (
        image_id,
        "image/webp" if not gif else "image/gif",
        owner,
        output.getvalue()
        )
    )
    con.commit()
    
def not_found(message="404"):
    headers = {
        "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
        "Pragma": "no-cache",
        "Expires": "0"
    }
    return Response(message, status=404, headers=headers)

def login_required(function_to_protect):
    @wraps(function_to_protect)
    def wrapper(*args, **kwargs):
        session = request_session()
        if session:
            if session_user(session):
                return function_to_protect(*args, **kwargs)
            else:
                return redirect(url_for("r_login"))
        else:
            return redirect(url_for("r_login"))
    return wrapper


@app.route("/<path:path>")
@app.route("/image/<path:path>")
def r_image(path):
    con = get_db()
    cur = con.cursor()
    cur.execute("SELECT id, kind, owner, date_uploaded, data FROM images WHERE filename = $0 OR id = $0", (path,))
    maybe = cur.fetchone()
    if maybe:
        id, kind, owner, date_uploaded, data = maybe
    else:
        return not_found()
    date = rowdate(date_uploaded)
    
    cur.execute("UPDATE images SET hits = hits + 1 WHERE id = ?", (id,))
    con.commit()

    response = make_response(data)
    response.last_modified = date
    response.headers.set("Content-Type", kind)
    response.headers.set("Content-Disposition", "inline")
    return response

@app.route("/thumbs/<path:path>")
def r_thumbs(path, retry=False):
    cur = get_db().cursor()
    path = path.split(".")[0]
    cur.execute("SELECT kind, owner, data FROM thumbs WHERE id = ?", (path,))
    
    maybe = cur.fetchone()
    if maybe:
        kind, owner, data = maybe
    else:
        # try and generate a thumb on the fly?
        if not retry:
            generate_thumb(path)
            return r_thumbs(path, retry=True)
        return not_found()
    response = make_response(data)
    response.headers.set("Content-Type", kind)
    return response

@app.route("/")
def r_index():
    me = session_user()
    taglist=get_public_tags()
    sort = request.args.get("sort") or "new"
    if me:
        images = get_user_visible_images(me, sort)
        auth = username(me)
        mytaglist = get_user_tags(me)
        taglist = [tag for tag in taglist if tag.id not in [t.id for t in mytaglist]]
    else:
        images = get_public_images(sort)
        auth = None
        mytaglist = None
    return render_template(
        "gallery.html", 
        auth=auth, 
        auth_id=me, 
        home=True, 
        images=images, 
        taglist=taglist, 
        mytaglist=mytaglist,
        sort=sort
    )

@app.route("/~<user>")
def r_user(user):
    cur = get_db().cursor()
    cur.execute("SELECT id, name FROM users WHERE id = ? OR name = ?", (user, user,))
    you_id, you = cur.fetchone()
    me = session_user()
    auth = None
    sort = request.args.get("sort") or "new"
    
    if me and me == you_id:
        auth = you
        images = get_user_images(you_id, sort)
        taglist = None
        mytaglist = get_user_tags(you_id)
    else:
        auth = username(me)
        images = get_user_public_images(you_id, sort)
        taglist = get_user_public_tags(you_id)
        mytaglist = None
            
    return render_template(
        "gallery.html", 
        auth=auth, 
        auth_id=me,
        user=you,
        images=images,
        taglist=taglist,
        mytaglist=mytaglist,
        sort=sort
    )

@app.route("/~<user>/<tag>")
def r_user_tag(user, tag):
    tag_id = find_tag(user, tag)
    if not tag_id:
        return not_found()
    
    sort = request.args.get("sort") or "new"
    
    tag = get_tag(tag_id)
    images = get_tag_images(tag_id, sort)
    
    me = session_user()
    return render_template(
        "gallery.html",
        auth=username(me),
        auth_id=me,
        tag=tag,
        images=images,
        sort=sort
    )

@app.route("/login", methods=["GET", "POST"])
def r_login():
    if request.method == "POST":
        existing_session = request.form.get("session")
        custom_token = request.form.get("custom")

        if existing_session:
            user = session_user(existing_session)
            if user:
                new_session(user)
                return redirect(url_for("r_settings"))
            else:
                return "unauthorized", 401
        elif custom_token:
            user = session_user()
            if user:
                s = new_session(user, hashed(custom_token))
                return redirect(url_for("r_settings"))
            else:
                return "unauthorized", 401
            
        
        cur = get_db().cursor()
        token = request.form.get("token")
        if not token:
            return render_template("login.html", error="token required")

        cur.execute("SELECT id FROM users WHERE token = ?", (token,))
        user = cur.fetchone()
        if not user:
            return render_template("login.html", error="um... this is embarassing")

        session = new_session(user[0])

        resp = make_response(redirect(url_for("r_index")))
        resp.set_cookie("session", session)
        return resp

    if session_user():
        return redirect(url_for("r_index"))

    return render_template("login.html")

@app.route("/logout", methods=["POST"])
@login_required
def r_logout():
    req_s =  request.form.get("session")
    if req_s:
        if req_s not in [s[0] for s in list_user_sessions(session_user())]:
            return "unauthorized", 401
        end_session(req_s)
        return redirect("/settings")
    
    me = request_session()
    end_session(me)
    return redirect("/")
    

@app.route("/upload", methods=["GET", "POST", "OPTIONS"])
@app.route("/uploads", methods=["GET", "POST", "OPTIONS"])
@login_required
def r_upload():
    MAX_UPLOAD_SIZE = 50000000 # bytes. 50mb. should be more than you'd ever want
    
    if request.method == "OPTIONS":
        resp = Response(status=204) # no content
        resp.headers.set("Allow", "OPTIONS, GET, POST")
        resp.headers.set("Accept-Post", ", ".join(SUPPORTED_IMAGE_TYPES) + ", audio/*, video/*")
        return resp

    tag = request.args.get("t")
    
    wants_json = request.args.get("json") or request.form.get("json")
    
    disposition = request.headers.get("Content-Disposition")
    wants_http = disposition.startswith("attachment") if disposition else False

    def error(e):
        if wants_json:
            return {
                "success": False,
                "error": e
            }, 400
        elif wants_http:
            return (e, 400)
        else:
            return render_template("upload.html", error=e, tag=tag)
    
    if request.method == "POST":
        
        if request.content_type and request.content_type.startswith("multipart/form-data"):
            filename_choice = request.form.get("filename") # keep | date | custom
            custom_filename = request.form.get("custom-filename")
            date = datetime.datetime.now(datetime.timezone.utc)

            file = request.files.get("file")
            if not file:
                return error("no image specified or something")

            data = file.read()
            file_content_type = file.content_type
            
            if file.content_length > MAX_UPLOAD_SIZE:
                return error("image too large.")
            
            if filename_choice == "date":
                # use their local time if we know it
                try:
                    local = date - datetime.timedelta(
                        minutes=int(request.headers.get("X-Timezone-Offset")))
                    filename = format_datetime(local, "safe")
                except:
                    filename = format_datetime(date, "safe") 
            elif filename_choice == "custom":
                if not custom_filename:
                    error("custom-filename must be supplied if you want to use it")
                filename = custom_filename

            elif filename_choice == "keep":
                filename = file.filename
            else:
                return error("filename must be one of keep, date, custom")
            
            if filename.isspace():
                return error("no filename provided")
            
        elif wants_http:
            data = request.data
            if not data:
                return error("no image provided")
            
            file_content_type = request.content_type or ""

            filename = pyrfc6266.parse_filename(disposition)
            if not filename:
                filename = str(uuid.uuid4()) + "." + file_content_type.split("/")[1]
            if request.content_length and request.content_length > MAX_UPLOAD_SIZE:
                return error("image too large")
            if len(data) > MAX_UPLOAD_SIZE:
                return error("image too large.")
            
        else:
            error("not sure how to handle this request")
        
        preserve_ext = False
        if file_content_type.startswith("audio/") or file_content_type.startswith("video/"):
            # be permissive here
            content_type = file_content_type
            preserve_ext = True
        else:
            # figure out the real content type
            try:
                with PILImage.open(io.BytesIO(data)) as im:
                    imformat = im.format
                    content_type = PILImage.MIME.get(imformat)
                    if getattr(im, "is_animated", False) and content_type != "image/gif":
                        im = ImageOps.exif_transpose(im)
                        im.getexif().clear()
                        outdata = io.BytesIO()
                        im.save(outdata, format=imformat, quality=95)
                        data = outdata.getvalue()
            except:
                return error("unsupported image type (pil couldn't read it)")
            
            if content_type == "image/mpo":
                content_type = "image/jpeg" # hack. idk why

            if content_type not in SUPPORTED_IMAGE_TYPES:        
                # assume we just don't know enough. perhaps this defeats the purpose
                content_type = file_content_type or "image/" + filename.split(".")[-1]
                preserve_ext = True
                
            content_ext = content_type.split("/")[-1]

        if preserve_ext:
            filename = safe_string(filename)
        else:
            # remove original extension (if any) in favour of one based on the content type
            orig_ext = filename.split(".")[-1]
            if orig_ext:
                filename = filename.removesuffix("." + orig_ext)

            filename = safe_string(filename + "." + content_ext)
        
        con = get_db()
        cur = con.cursor()
            
        # anti-clash mechanism
        parts = filename.rsplit(".", 1)
        stem = parts[0]
        ext = "." + parts[1] if len(parts) > 1 else ""
        uniquename = lambda n: stem + "_" + str(n) + ext if n > 0 else stem + ext
        find_image = lambda filename: cur.execute("SELECT id FROM images WHERE filename = ?", (filename,)) and cur.fetchone()

        n = 0
        while find_image(uniquename(n)):
            n += 1
            
        filename = uniquename(n)
        # end of anti-clash mechanism
        
        creation_date = datetime.datetime.now()
        maybe_creation_ts = request.args.get("datecreated")
        if maybe_creation_ts:
            creation_date = datetime.datetime.fromtimestamp(float(maybe_creation_ts))

        # id PRIMARY KEY, filename, kind, owner, date_uploaded, data BLOB
        image_id = str(uuid.uuid4())
        user = session_user()
        con.execute("INSERT INTO images VALUES (?, ?, ?, ?, ?, ?, 0)", (
            image_id, 
            filename, 
            content_type,
            user,
            creation_date,
            data,
            )
        )
        con.commit()
        
        if tag:
            # add the tag we carried over from the tag page's upload button
            t = find_tag(user, tag)
            tag_image(image_id, t)
            
                
        # redirect upon success
        image_url = url_for("r_index", _external=True) + filename

        if wants_json:
            res = {
                "success": True,
                "path": image_url
            }
            if tag:
                res['redirect'] = "/~" + username(user) + "/" + tag
                
            return res
        elif wants_http:
            resp = Response(status=201) # created
            resp.headers.set("Location", image_url)
            return resp
        else:
            if tag:
                return redirect(url_for("r_index") + "/~" + username(user) + "/" + tag)
            else:
                return redirect(image_url)

    # make sure to pass along the tag to be added from the url into the form
    return render_template("upload.html", tag=tag)


@app.route("/details", methods=["GET"])
def r_details():
    f = request.args.get("f")
    if not f:
        return not_found(render_template("details.html"))
    
    image = get_image_info(f)
    if not image:
        return not_found(render_template("details.html"))
    
    me = session_user()
    if me:
        if me != image.owner:
            # don't show priv tags here
            image.tags = [t for t in image.tags if t.public]

        available_tags = get_user_tags(me)
        available_tags.extend(get_global_tags())
        available_tags = [t for t in available_tags if t not in image.tags]
    else:
        available_tags = []
    
    return render_template("details.html", image=image, auth=me, available_tags=available_tags)

@app.route("/edit/tags", methods=["POST"])
def r_edit_tags():
    f = request.args.get("f")
    add = request.args.get("add")
    rem = request.args.get("rem")
    
    if not f:
        return "f required", 400
    if not add and not rem:
        return "add or rem required", 400
    
    owner = get_image_owner(f)
    if not owner:
        # prob no image
        return "image not found", 400
    me = session_user()
    if owner != me:
        return "unauthorized to edit image", 400
    
    # get to the point
    if add:
        to_add = add.split(",")
        for tag_id in to_add:
            tag_image(f, tag_id)
    if rem:
        to_rem = rem.split(",")
        for tag_id in to_rem:
            untag_image(f, tag_id)
    
    # bring us back
    original_page = request.args.get("p")
    if original_page == "tag":
        tag = get_tag(tag_id)
        return redirect("/~" + tag.owner_name + "/" + tag.name)
    return redirect(url_for("r_details", f=f))

@app.route("/edit/delete", methods=["POST"])
def r_edit_delete():
    f = request.args.get("f")
    
    if not f:
        return "f required", 400
    
    owner = get_image_owner(f)
    if not owner:
        # prob no image
        return "image not found", 400
    me = session_user()
    if owner != me:
        return "unauthorized to edit image", 400
    
    # get to the point
    delete_image(f)
    
    # bring us back
    original_page = request.args.get("p")
    if original_page == "home":
        return redirect("/")
    elif original_page == "user":
        return redirect("/~" + username(me))
    elif original_page == "tag":
        tag = request.args.get("t")
        return redirect("/~" + username(me) + "/" + tag)

    return redirect("/")
    



@app.route("/edit/delete/tag", methods=["POST"])
def r_edit_delete_tag():
    t = request.args.get("t")
    if not t:
        return "t required", 400
    
    tag = get_tag(t)
    if not tag:
        return not_found("tag not found")
    me = session_user()
    if tag.owner != me:
        return "unauthorized to edit tag" + tag.owner + me, 400
    
    delete_tag(t)
    return redirect("/~" + username(me))

@app.route("/edit/tag", methods=["POST"])
def r_edit_tag():
    tag = request.form.get("tag")
    if not tag:
        return "tag required", 400
    
    tag = get_tag(tag)
    if not tag:
        return not_found("tag not found")
    me = session_user()
    if tag.owner != me:
        return "unauthorized to edit tag" + tag.owner + me, 400
    
    name = safe_string(request.form.get("name"))
    public = True if request.form.get("public") else False
    color = request.form.get("color")
    color = color if color != "#0000ff" else None
    submit = request.form.get("submit")

    if submit == "save":
        update_tag(tag.id, name, public, color)
        return redirect("/~" + username(me) + "/" + name)
    elif submit == "delete tag":
        delete_tag(tag.id)
        return redirect("/~" + username(me))
    else:
        return f"unknown action '{submit}'", 400
    
    

@app.route("/details/tag", methods=["GET"])
def r_details_tag():
    t = request.args.get("t")
    if not t:
        return "t required", 400
    
    tag = get_tag(t)
    if not tag:
        return not_found(render_template("tag.html"))
    me = session_user()
    if tag.owner != me:
        return "unauthorized to edit tag" + tag.owner + me, 400
    
    return render_template("tag.html", tag=tag)

@app.route("/details/tag/new", methods=["GET"])
def r_details_tag_new():
    # create and go to edit
    for_image = request.args.get("for")
    
    me = session_user()
    base = "newtag"
    placeholder = lambda n: base + str(n) if n > 0 else base
    
    n = 0
    while find_tag(me, placeholder(n)):
        n += 1
        
    tag_id = create_tag(placeholder(n), me, False)
    
    if for_image:
        tag_image(for_image, tag_id)
    
    return redirect(url_for("r_details_tag", t=tag_id))

@app.route("/settings")
@login_required
def r_settings():
    user = session_user()
    sessions = list_user_sessions(user)
    
    return render_template(
        "settings.html", 
        user=user, 
        auth=username(user), 
        sessions=sessions, 
        request_session=request_session()
    )
