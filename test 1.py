from flask import Flask, render_template_string, request, redirect, session
from flask_socketio import SocketIO, emit, join_room, leave_room
import random, string, time, eventlet
eventlet.monkey_patch()

app = Flask(__name__)
app.secret_key = "imposteur_ultra_key"
socketio = SocketIO(app, manage_session=False)

WORDS = [
    "Pizza","Avion","Hôpital","Plage","École","Forêt",
    "Téléphone","Mosquée","Stade","Hôtel","Cinéma",
    "Bateau","Montagne","Marché","Aéroport","Bibliothèque"
]

rooms = {}  # Structure : room_code : {players: [], dealer: idx, vote: {}, eliminated: []}

MAX_PLAYERS = 30
MIN_PLAYERS = 2
VOTE_TIME = 60  # seconds

# ---------- UTILITAIRE ----------
def generate_code(n=5):
    return ''.join(random.choices(string.ascii_uppercase + string.digits, k=n))

def assign_words(players):
    n = len(players)
    common_word = random.choice(WORDS)
    imposteur_word = random.choice([w for w in WORDS if w != common_word])
    imposteur_count = max(1, n//5)
    imposteurs = random.sample(range(n), imposteur_count)
    for i, p in enumerate(players):
        p['word'] = imposteur_word if i in imposteurs else common_word
        p['imposteur'] = i in imposteurs

# ---------- ROUTES ----------
@app.route("/", methods=["GET", "POST"])
def home():
    if request.method=="POST":
        name = request.form.get("name").strip()
        if not name:
            return "Nom vide",400
        action = request.form.get("action")
        if action=="create":
            code = generate_code()
            rooms[code] = {"players":[{"name":name,"sid":None}], "dealer":0, "vote":{}, "eliminated":[]}
            assign_words(rooms[code]["players"])
            return redirect(f"/room/{code}?name={name}")
        elif action=="join":
            code = request.form.get("code").upper()
            if code not in rooms:
                return "Salle introuvable",400
            if len(rooms[code]["players"])>=MAX_PLAYERS:
                return "Salle pleine",400
            rooms[code]["players"].append({"name":name,"sid":None})
            assign_words(rooms[code]["players"])
            return redirect(f"/room/{code}?name={name}")
    return render_template_string(HOME_HTML)

@app.route("/room/<code>")
def room(code):
    name = request.args.get("name","")
    if code not in rooms:
        return "Salle introuvable",400
    return render_template_string(ROOM_HTML, code=code, name=name)

# ---------- SOCKET ----------
@socketio.on("join")
def on_join(data):
    code = data["code"]
    name = data["name"]
    sid = request.sid
    join_room(code)
    for p in rooms[code]["players"]:
        if p["name"]==name:
            p["sid"]=sid
    emit("update", rooms[code], room=code)

@socketio.on("reveal")
def on_reveal(data):
    code = data["code"]
    sid = request.sid
    player = next((p for p in rooms[code]["players"] if p["sid"]==sid), None)
    if player:
        emit("reveal_word", player["word"], room=sid)

@socketio.on("start_vote")
def start_vote(data):
    code = data["code"]
    rooms[code]["vote"]={}
    socketio.start_background_task(vote_timer, code)

def vote_timer(code):
    start = time.time()
    while time.time()-start<VOTE_TIME:
        if len(rooms[code]["vote"])>=len(rooms[code]["players"])-len(rooms[code]["eliminated"]):
            break
        eventlet.sleep(1)
    tally_votes(code)

@socketio.on("vote")
def on_vote(data):
    code = data["code"]
    target = data["target"]
    sid = request.sid
    rooms[code]["vote"][sid]=target
    if len(rooms[code]["vote"])>=len(rooms[code]["players"])-len(rooms[code]["eliminated"]):
        tally_votes(code)

def tally_votes(code):
    votes = {}
    for v in rooms[code]["vote"].values():
        votes[v]=votes.get(v,0)+1
    if votes:
        target_sid=max(votes,key=votes.get)
        target_player = next((p for p in rooms[code]["players"] if p["sid"]==target_sid),None)
        if target_player:
            rooms[code]["eliminated"].append(target_sid)
    # Dealer passe au joueur suivant
    rooms[code]["dealer"]=(rooms[code]["dealer"]+1)%len(rooms[code]["players"])
    rooms[code]["vote"]={}
    socketio.emit("update", rooms[code], room=code)

# ---------- HTML ----------
HOME_HTML = """
<!DOCTYPE html><html lang="fr"><head><meta charset="UTF-8"><title>Jeu</title></head>
<body>
<h1>Créer ou rejoindre une salle</h1>
<form method="post">
<input name="name" placeholder="Ton pseudo" required>
<button type="submit" name="action" value="create">Créer une salle</button>
<br><br>
<input name="code" placeholder="Code salle">
<button type="submit" name="action" value="join">Rejoindre salle</button>
</form>
</body></html>
"""

ROOM_HTML = """
<!DOCTYPE html><html lang="fr"><head><meta charset="UTF-8"><title>Salle {{code}}</title>
<script src="https://cdn.socket.io/4.7.2/socket.io.min.js"></script>
</head><body>
<h2>Salle {{code}} - Joueur : {{name}}</h2>
<div id="players"></div>
<div id="dealer"></div>
<div id="word">••••••</div>
<button onclick="reveal()">👁️ Révéler le mot</button>
<button onclick="startVote()">🗳️ Voter</button>

<script>
var socket = io();
var code="{{code}}";
var name="{{name}}";
socket.emit("join",{code:code,name:name});

function reveal(){
    socket.emit("reveal",{code:code});
}

function startVote(){
    socket.emit("start_vote",{code:code});
}

socket.on("reveal_word",function(word){
    document.getElementById("word").innerText=word;
});

socket.on("update",function(data){
    var html="";
    for(var i=0;i<data.players.length;i++){
        var p = data.players[i];
        html+= p.name + (data.eliminated.includes(p.sid) ? " ❌" : "") + "<br>";
    }
    document.getElementById("players").innerHTML=html;
    document.getElementById("dealer").innerText="Dealer : "+data.players[data.dealer].name;
});
</script>
</body></html>
"""

# ---------- LANCEMENT ----------
if __name__=="__main__":
    socketio.run(app, host="0.0.0.0", port=5000)
