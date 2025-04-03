# imagehost 2

based on the [original concept](https://gitlab.com/hazel_meow/imagehost/) but rewritten in python+flask+sqlite and with some more bells n whistles.

the interface is largely the same, and the json api is compatible.

## instructions
you'll want to 
- have python (some recent 3.x)
- create a virtualenv (`python -m venv venv`)
- activate it (`source venv/bin/activate`)
- install dependencies (`pip install -r requirements.txt`)
- initialize the database (`python initialize.py`)
- add some users (`python useradd.py`)
- run the server (`flask --app main run --debug` or `gunicorn -w 4 -b 0.0.0.0:5000 'main:app'`)

adjust ingredients to taste.