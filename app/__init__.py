from flask import Flask
from flask_session import Session
import redis, os, secrets

app = Flask(__name__)

# Set SECRET_KEY in any shared or deployed setup. Without it, a random key is made at
# startup, which is fine locally but signs everyone out whenever the server restarts.
app.secret_key = os.getenv('SECRET_KEY')
if not app.secret_key:
    app.secret_key = secrets.token_hex(32)
    app.logger.warning('SECRET_KEY is not set; using a random key for this run.')

app.config['SESSION_TYPE'] = 'redis'
app.config['SESSION_PERMANENT'] = False
app.config['SESSION_USE_SIGNER'] = True
app.config['SESSION_REDIS'] = redis.from_url('redis://127.0.0.1:6379')

from app.icons import sf
app.jinja_env.globals['sf'] = sf

from app import routes
server_session = Session(app)
