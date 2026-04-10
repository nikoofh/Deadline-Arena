import sqlite3
import random
import uuid
import time
import math
from flask import Flask, render_template, request, jsonify
from flask_socketio import SocketIO, emit, join_room, leave_room

app = Flask(__name__)
app.config['SECRET_KEY'] = 'math_battle_pro_final'
socketio = SocketIO(app, cors_allowed_origins="*")

waiting_players = []
active_games = {}
private_rooms = {}


def init_db():
    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()
    cursor.execute('''
                   CREATE TABLE IF NOT EXISTS users
                   (
                       id
                       INTEGER
                       PRIMARY
                       KEY
                       AUTOINCREMENT,
                       nickname
                       TEXT
                       UNIQUE
                       NOT
                       NULL,
                       password
                       TEXT
                       NOT
                       NULL,
                       rating_oge_math
                       INTEGER
                       DEFAULT
                       0,
                       rating_oge_inf
                       INTEGER
                       DEFAULT
                       0,
                       rating_ege_math
                       INTEGER
                       DEFAULT
                       0,
                       rating_ege_inf
                       INTEGER
                       DEFAULT
                       0,
                       exam_type
                       TEXT
                       DEFAULT
                       'oge',
                       subject
                       TEXT
                       DEFAULT
                       'math',
                       last_change
                       TEXT
                       DEFAULT
                       "0"
                   )
                   ''')
    # Безопасное добавление новых колонок для старых баз данных
    cols = ['rating_oge_math', 'rating_oge_inf', 'rating_ege_math', 'rating_ege_inf', 'exam_type', 'subject',
            'last_change']
    for col in cols:
        try:
            if col in ['exam_type', 'subject']:
                cursor.execute(
                    f'ALTER TABLE users ADD COLUMN {col} TEXT DEFAULT "oge" if "{col}"=="exam_type" else "math"')
            elif col == 'last_change':
                cursor.execute(f'ALTER TABLE users ADD COLUMN {col} TEXT DEFAULT "0"')
            else:
                cursor.execute(f'ALTER TABLE users ADD COLUMN {col} INTEGER DEFAULT 0')
        except sqlite3.OperationalError:
            pass
    conn.commit()
    conn.close()


init_db()


def apply_match_result(winner_nick, loser_nick, is_private, exam_type, subject):
    if is_private or not winner_nick:
        return 0, 0, "0", "0"

    # Защита от кривых данных
    if exam_type not in ['oge', 'ege']: exam_type = 'oge'
    if subject not in ['math', 'inf']: subject = 'math'

    col_name = f"rating_{exam_type}_{subject}"

    try:
        conn = sqlite3.connect('database.db', timeout=10)
        cursor = conn.cursor()

        cursor.execute(f'SELECT {col_name} FROM users WHERE nickname = ?', (winner_nick,))
        w_row = cursor.fetchone()
        wr = (w_row[0] if w_row else 0) + 30
        cursor.execute(f'UPDATE users SET {col_name} = ?, last_change = "+30" WHERE nickname = ?', (wr, winner_nick))

        lr = 0
        if loser_nick:
            cursor.execute(f'SELECT {col_name} FROM users WHERE nickname = ?', (loser_nick,))
            l_row = cursor.fetchone()
            lr = max(0, (l_row[0] if l_row else 0) - 30)
            cursor.execute(f'UPDATE users SET {col_name} = ?, last_change = "-30" WHERE nickname = ?', (lr, loser_nick))

        conn.commit()
        conn.close()
        return wr, lr, "+30", "-30"
    except Exception as e:
        print(f"ОШИБКА БАЗЫ ДАННЫХ: {e}")
        return 0, 0, "0", "0"


def normalize_answer(s):
    if s is None:
        return ""
    return str(s).strip().replace(" ", "").replace(",", ".").lower()


def _oge_math_linear():
    a = random.randint(2, 12)
    x = random.randint(1, 28)
    b = random.randint(-25, 25)
    c = a * x + b
    if b == 0:
        left = f"{a}x"
    elif b > 0:
        left = f"{a}x + {b}"
    else:
        left = f"{a}x − {abs(b)}"
    return f"ОГЭ (математика). Решите уравнение: {left} = {c}. Найдите x.", str(x)


def _oge_math_area():
    a, b = random.randint(3, 18), random.randint(3, 18)
    return f"ОГЭ (математика). Площадь прямоугольника со сторонами {a} см и {b} см (в см²)?", str(a * b)


def _oge_math_percent_of():
    n = random.choice([80, 100, 120, 200, 250, 400, 500])
    p = random.choice([5, 10, 12, 15, 20, 25])
    return f"ОГЭ (математика). Сколько составляет {p}% от {n}?", str(n * p // 100)


def _oge_math_discount():
    p = random.choice([10, 20, 25])
    for _ in range(80):
        original = random.randint(40, 400)
        if original * (100 - p) % 100 == 0:
            sale = original * (100 - p) // 100
            return (
                f"ОГЭ (математика). Цена после скидки {p}% составила {sale} руб. Какова была цена до скидки?",
                str(original),
            )
    return _oge_math_percent_of()


def _oge_math_gcd_lcm():
    if random.random() < 0.5:
        a, b = random.randint(12, 72), random.randint(12, 72)
        return f"ОГЭ (математика). НОД({a}, {b}) = ?", str(math.gcd(a, b))
    a, b = random.randint(4, 22), random.randint(4, 22)
    g = math.gcd(a, b)
    lcm = a * b // g
    return f"ОГЭ (математика). НОК({a}, {b}) = ?", str(lcm)


def _oge_math_arith():
    op = random.choice(["+", "−"])
    if op == "+":
        a, b = random.randint(15, 99), random.randint(15, 99)
        return f"ОГЭ (математика). Вычислите: {a} + {b}.", str(a + b)
    a = random.randint(40, 99)
    b = random.randint(10, a - 1)
    return f"ОГЭ (математика). Вычислите: {a} − {b}.", str(a - b)


def _ege_math_power():
    n = random.randint(5, 12)
    return f"ЕГЭ (математика). Вычислите 2^{n}.", str(2**n)


def _ege_math_log2():
    n = random.randint(4, 10)
    v = 2**n
    return f"ЕГЭ (математика). log₂{v} = ? (целый ответ)", str(n)


def _ege_math_vieta():
    r1, r2 = random.randint(1, 14), random.randint(1, 14)
    s, pr = r1 + r2, r1 * r2
    if random.random() < 0.5:
        return (
            f"ЕГЭ (математика). У x² − {s}x + {pr} = 0 корни целые. Произведение корней?",
            str(pr),
        )
    return f"ЕГЭ (математика). У x² − {s}x + {pr} = 0 корни целые. Сумма корней?", str(s)


def _ege_math_derivative():
    k = random.randint(2, 6)
    x0 = random.randint(1, 5)
    return f"ЕГЭ (математика). f(x) = {k}x². Найдите f'({x0}).", str(2 * k * x0)


def _ege_math_comb():
    n = random.randint(5, 10)
    k = random.randint(2, min(4, n - 1))
    return f"ЕГЭ (математика). C({n},{k}) — число сочетаний?", str(math.comb(n, k))


def _ege_math_progression():
    a1 = random.randint(2, 15)
    d = random.randint(2, 8)
    n = random.randint(5, 12)
    an = a1 + d * (n - 1)
    return (
        f"ЕГЭ (математика). Арифметическая прогрессия: a₁ = {a1}, d = {d}. Найдите a{n}.",
        str(an),
    )


def _oge_inf_bin_dec():
    n = random.randint(9, 62)
    bits = bin(n)[2:]
    return f"ОГЭ (информатика). Переведите {bits} из двоичной СС в десятичную.", str(n)


def _oge_inf_dec_bin():
    n = random.randint(17, 127)
    return (
        f"ОГЭ (информатика). Переведите {n} из десятичной в двоичную (только цифры 0 и 1, без пробелов).",
        bin(n)[2:],
    )


def _oge_inf_memory_bits():
    if random.random() < 0.5:
        kb = random.choice([1, 2, 4, 8])
        return f"ОГЭ (информатика). Сколько байт в {kb} Кбайт?", str(kb * 1024)
    n = random.randint(6, 32)
    b = math.ceil(math.log2(n)) if n > 1 else 1
    return f"ОГЭ (информатика). Минимум сколько бит нужно для кодирования {n} различных значений?", str(b)


def _oge_inf_logic():
    a, b = random.choice([0, 1]), random.choice([0, 1])
    op = random.choice(["∧", "∨"])
    if op == "∧":
        return f"ОГЭ (информатика). A={a}, B={b}. Чему равно A ∧ B (0 или 1)?", str(a & b)
    return f"ОГЭ (информатика). A={a}, B={b}. Чему равно A ∨ B (0 или 1)?", str(a | b)


def _oge_inf_static():
    pool = [
        ("ОГЭ (информатика). Сколько бит в одном байте?", "8"),
        ("ОГЭ (информатика). 2^8 = ?", "256"),
        ("ОГЭ (информатика). Сколько различных значений можно закодировать 4 битами?", "16"),
        ("ОГЭ (информатика). Восьмеричное 17₈ в десятичной СС?", "15"),
    ]
    return random.choice(pool)


def _ege_inf_bin_hex():
    if random.random() < 0.5:
        n = random.randint(40, 255)
        bits = bin(n)[2:]
        return f"ЕГЭ (информатика). Двоичная запись {bits} — число в десятичной СС?", str(n)
    n = random.randint(50, 400)
    h = hex(n)[2:].upper()
    return f"ЕГЭ (информатика). Шестнадцатеричное {h} в десятичной СС?", str(n)


def _ege_inf_memory():
    pool = [
        ("ЕГЭ (информатика). Сколько байт в 4 Кбайт?", str(4 * 1024)),
        ("ЕГЭ (информатика). 2^16 = ?", str(65536)),
        ("ЕГЭ (информатика). Сколько Кбайт в 1 Мбайт?", str(1024)),
    ]
    return random.choice(pool)


def _ege_inf_ip_subnet():
    """Упрощённая задача на количество адресов в маске /n для малых n."""
    host_bits = random.randint(3, 6)
    n = 32 - host_bits
    count = 2**host_bits
    return (
        f"ЕГЭ (информатика). В IPv4 маска /{n} оставляет {host_bits} бит под хост. Сколько IP-адресов в подсети (включая сеть и broadcast)?",
        str(count),
    )


def get_task(exam_type, subject):
    if subject == "math":
        if exam_type == "ege":
            return random.choice(
                [
                    _ege_math_power,
                    _ege_math_log2,
                    _ege_math_vieta,
                    _ege_math_derivative,
                    _ege_math_comb,
                    _ege_math_progression,
                    _oge_math_arith,
                ]
            )()
        return random.choice(
            [
                _oge_math_linear,
                _oge_math_area,
                _oge_math_percent_of,
                _oge_math_discount,
                _oge_math_gcd_lcm,
                _oge_math_arith,
            ]
        )()
    if exam_type == "ege":
        return random.choice(
            [
                _ege_inf_bin_hex,
                _ege_inf_memory,
                _ege_inf_ip_subnet,
                _oge_inf_bin_dec,
                _oge_inf_dec_bin,
            ]
        )()
    return random.choice(
        [
            _oge_inf_bin_dec,
            _oge_inf_dec_bin,
            _oge_inf_memory_bits,
            _oge_inf_logic,
            _oge_inf_static,
        ]
    )()


@app.route('/')
def index(): return render_template('прааект.html')


@app.route('/auth', methods=['POST'])
def auth():
    data = request.json
    nick, password = data.get('nickname', '').strip(), data.get('password', '').strip()
    if not nick or not password: return jsonify({"status": "error", "message": "Заполни все поля!"})

    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()
    cursor.execute('SELECT password, exam_type, subject, last_change FROM users WHERE nickname = ?', (nick,))
    user = cursor.fetchone()

    if user:
        if user[0] == password:
            exam, subj, l_change = user[1] or 'oge', user[2] or 'math', user[3] or '0'
            col_name = f"rating_{exam}_{subj}"
            cursor.execute(f'SELECT {col_name} FROM users WHERE nickname = ?', (nick,))
            rating = cursor.fetchone()[0]
            conn.close()
            return jsonify(
                {"status": "success", "rating": rating, "last_change": l_change, "exam_type": exam, "subject": subj,
                 "message": "С возвращением!"})
        conn.close()
        return jsonify({"status": "error", "message": "Неверный пароль!"})
    else:
        cursor.execute(
            'INSERT INTO users (nickname, password, rating_oge_math, exam_type, subject) VALUES (?, ?, 0, "oge", "math")',
            (nick, password))
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "rating": 0, "last_change": "0", "exam_type": "oge", "subject": "math",
                        "message": "Аккаунт создан!"})


@app.route('/update_settings', methods=['POST'])
def update_settings():
    data = request.json
    nick, exam_type, subject = data.get('nickname'), data.get('exam_type'), data.get('subject')

    if nick and exam_type in ['oge', 'ege'] and subject in ['math', 'inf']:
        col_name = f"rating_{exam_type}_{subject}"
        conn = sqlite3.connect('database.db')
        cursor = conn.cursor()
        cursor.execute('UPDATE users SET exam_type = ?, subject = ? WHERE nickname = ?', (exam_type, subject, nick))
        cursor.execute(f'SELECT {col_name} FROM users WHERE nickname = ?', (nick,))
        new_rating = cursor.fetchone()[0]
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "new_rating": new_rating})
    return jsonify({"status": "error"})


@app.route('/get_leaderboard')
def get_leaderboard():
    exam = request.args.get('exam', 'oge')
    subj = request.args.get('subject', 'math')
    if exam not in ['oge', 'ege'] or subj not in ['math', 'inf']: return jsonify([])

    col_name = f"rating_{exam}_{subj}"
    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()
    cursor.execute(f'SELECT nickname, {col_name} FROM users ORDER BY {col_name} DESC LIMIT 10')
    top = cursor.fetchall()
    conn.close()
    return jsonify([{"nickname": p[0], "rating": p[1]} for p in top])


@app.route('/random_task')
def random_task():
    exam = request.args.get('exam', 'oge')
    subj = request.args.get('subject', 'math')
    if exam not in ('oge', 'ege'):
        exam = 'oge'
    if subj not in ('math', 'inf'):
        subj = 'math'
    q, a = get_task(exam, subj)
    return jsonify({'task': q, 'answer': a})


@socketio.on('find_game')
def handle_find_game(data):
    global waiting_players
    sid, nick = request.sid, data['nickname']

    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()
    cursor.execute('SELECT exam_type, subject FROM users WHERE nickname = ?', (nick,))
    user_data = cursor.fetchone()

    if not user_data:
        conn.close()
        return

    exam_type, subject = user_data[0] or 'oge', user_data[1] or 'math'
    col_name = f"rating_{exam_type}_{subject}"
    cursor.execute(f'SELECT {col_name} FROM users WHERE nickname = ?', (nick,))
    rating = cursor.fetchone()[0]
    conn.close()

    player_data = {
        'sid': sid, 'nickname': nick, 'rating': rating,
        'exam_type': exam_type, 'subject': subject, 'join_time': time.time()
    }

    if not any(p['sid'] == sid for p in waiting_players):
        waiting_players.append(player_data)

    best_match_idx = -1
    min_rating_diff = float('inf')
    now = time.time()

    for i, p in enumerate(waiting_players):
        if p['sid'] == sid: continue
        if p['exam_type'] == exam_type and p['subject'] == subject:
            diff = abs(p['rating'] - rating)
            wait_time = now - p['join_time']
            allowed_diff = 50 + (int(wait_time / 5) * 50)

            if diff <= allowed_diff and diff < min_rating_diff:
                min_rating_diff = diff
                best_match_idx = i

    if best_match_idx != -1:
        p1 = [p for p in waiting_players if p['sid'] == sid][0]
        p2 = waiting_players.pop(best_match_idx)
        waiting_players.remove(p1)

        room_id = f"room_{uuid.uuid4().hex}"
        join_room(room_id, sid=p1['sid']);
        join_room(room_id, sid=p2['sid'])

        task_q, task_a = get_task(exam_type, subject)
        active_games[room_id] = {
            'finished': False, 'is_private': False, 'game_mode': 'classic', 'target_score': 3,
            'exam_type': exam_type, 'subject': subject,
            'current_answer': task_a,
            'scores': {p1['nickname']: 0, p2['nickname']: 0},
            'players': {p1['sid']: p1['nickname'], p2['sid']: p2['nickname']}
        }
        emit('game_start',
             {'task': task_q, 'opponent': p2['nickname'], 'room': room_id, 'target': 3, 'mode': 'classic'},
             room=p1['sid'])
        emit('game_start',
             {'task': task_q, 'opponent': p1['nickname'], 'room': room_id, 'target': 3, 'mode': 'classic'},
             room=p2['sid'])
    else:
        count_similar = sum(1 for p in waiting_players if p['exam_type'] == exam_type and p['subject'] == subject)
        emit('queue_update', {'count': count_similar}, room=sid)


@socketio.on('cancel_ranked')
def handle_cancel_ranked():
    global waiting_players
    waiting_players = [p for p in waiting_players if p['sid'] != request.sid]


@socketio.on('create_private')
def handle_create_private(data):
    r_name, pwd = data.get('room_name').strip(), data.get('password').strip()
    mode = data.get('game_mode', 'classic')
    target_score = int(data.get('target_score', 3)) if mode == 'classic' else 999

    if not r_name or not pwd: emit('private_error', {'message': 'Заполни название и пароль!'}); return
    if r_name in private_rooms: emit('private_error', {'message': 'Комната уже существует!'}); return

    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()
    cursor.execute('SELECT exam_type, subject FROM users WHERE nickname = ?', (data.get('nickname'),))
    res = cursor.fetchone()
    conn.close()
    exam_type = res[0] if res and res[0] else 'oge'
    subject = res[1] if res and res[1] else 'math'

    private_rooms[r_name] = {
        'password': pwd,
        'game_mode': mode,
        'target_score': target_score,
        'exam_type': exam_type,
        'subject': subject,
        'creator': {'sid': request.sid, 'nickname': data.get('nickname')}
    }
    emit('private_waiting', {'room_name': r_name})


@socketio.on('cancel_private')
def handle_cancel_private(data):
    r_name = data.get('room_name')
    if r_name in private_rooms: del private_rooms[r_name]


@socketio.on('join_private')
def handle_join_private(data):
    r_name, pwd, nick, sid = data.get('room_name').strip(), data.get('password').strip(), data.get(
        'nickname'), request.sid
    if r_name not in private_rooms: emit('private_error', {'message': 'Комната не найдена!'}); return
    if private_rooms[r_name]['password'] != pwd: emit('private_error', {'message': 'Неверный пароль!'}); return

    room_info = private_rooms[r_name]
    p1, p2 = room_info['creator'], {'sid': sid, 'nickname': nick}
    mode, target = room_info['game_mode'], room_info['target_score']
    exam_type, subject = room_info['exam_type'], room_info['subject']

    game_room_id = f"priv_{uuid.uuid4().hex}"
    join_room(game_room_id, sid=p1['sid']);
    join_room(game_room_id, sid=p2['sid'])
    task_q, task_a = get_task(exam_type, subject)

    base_time = 120 if exam_type == 'ege' else 60

    active_games[game_room_id] = {
        'finished': False, 'is_private': True, 'game_mode': mode, 'target_score': target,
        'round_time': base_time if mode == 'survival' else 600,
        'exam_type': exam_type, 'subject': subject,
        'current_answer': task_a,
        'scores': {p1['nickname']: 0, p2['nickname']: 0},
        'players': {p1['sid']: p1['nickname'], p2['sid']: p2['nickname']}
    }
    del private_rooms[r_name]

    emit('game_start',
         {'task': task_q, 'opponent': p2['nickname'], 'room': game_room_id, 'target': target, 'mode': mode,
          'round_time': active_games[game_room_id]['round_time']}, room=p1['sid'])
    emit('game_start',
         {'task': task_q, 'opponent': p1['nickname'], 'room': game_room_id, 'target': target, 'mode': mode,
          'round_time': active_games[game_room_id]['round_time']}, room=p2['sid'])


@socketio.on('submit_answer')
def handle_answer(data):
    room_id, nickname = data.get('room'), data['nickname']
    if room_id not in active_games or active_games[room_id]['finished']: return

    game = active_games[room_id]

    if normalize_answer(data.get('answer')) == normalize_answer(game['current_answer']):
        game['scores'][nickname] += 1

        if game['game_mode'] == 'survival':
            game['round_time'] = max(10, int(game['round_time'] * 0.95))
            new_q, new_a = get_task(game['exam_type'], game['subject'])
            game['current_answer'] = new_a
            emit('next_round', {'scores': game['scores'], 'task': new_q, 'round_time': game['round_time']},
                 room=room_id)
        else:
            if game['scores'][nickname] >= game['target_score']:
                game['finished'] = True
                winner_sid = request.sid
                winner_nick = nickname
                loser_sid = next((s for s in game['players'] if s != winner_sid), None)
                loser_nick = game['players'].get(loser_sid)

                w_rating, l_rating, change_w, change_l = apply_match_result(winner_nick, loser_nick, game['is_private'],
                                                                            game['exam_type'], game['subject'])

                emit('match_over',
                     {'result': 'win', 'new_rating': w_rating, 'change': change_w, 'scores': game['scores']},
                     room=winner_sid)
                if loser_sid: emit('match_over', {'result': 'lose', 'new_rating': l_rating, 'change': change_l,
                                                  'scores': game['scores'], 'winner': winner_nick}, room=loser_sid)
                del active_games[room_id]
            else:
                new_q, new_a = get_task(game['exam_type'], game['subject'])
                game['current_answer'] = new_a
                emit('next_round', {'scores': game['scores'], 'task': new_q}, room=room_id)
    else:
        emit('wrong_answer', room=request.sid)


@socketio.on('time_up')
def handle_time_up(data):
    room_id = data.get('room')
    if room_id not in active_games or active_games[room_id]['finished']: return
    game = active_games[room_id]

    game['finished'] = True
    p1_sid, p2_sid = list(game['players'].keys())
    p1_nick, p2_nick = game['players'][p1_sid], game['players'][p2_sid]
    s1, s2 = game['scores'][p1_nick], game['scores'][p2_nick]

    winner_sid, loser_sid, winner_nick, loser_nick = None, None, None, None
    if s1 > s2:
        winner_sid, loser_sid = p1_sid, p2_sid
        winner_nick, loser_nick = p1_nick, p2_nick
    elif s2 > s1:
        winner_sid, loser_sid = p2_sid, p1_sid
        winner_nick, loser_nick = p2_nick, p1_nick

    if winner_nick:
        w_rating, l_rating, change_w, change_l = apply_match_result(winner_nick, loser_nick, game['is_private'],
                                                                    game['exam_type'], game['subject'])
        emit('match_over', {'result': 'win', 'new_rating': w_rating, 'change': change_w, 'scores': game['scores'],
                            'msg': 'Время вышло! Вы выиграли по очкам.'}, room=winner_sid)
        emit('match_over', {'result': 'lose', 'new_rating': l_rating, 'change': change_l, 'scores': game['scores'],
                            'msg': f'Время вышло! Победил {winner_nick}.'}, room=loser_sid)
    else:
        conn = sqlite3.connect('database.db')
        cursor = conn.cursor()
        col_name = f"rating_{game['exam_type']}_{game['subject']}"
        cursor.execute(f'SELECT {col_name} FROM users WHERE nickname = ?', (p1_nick,))
        p1_r = cursor.fetchone()[0]
        cursor.execute(f'SELECT {col_name} FROM users WHERE nickname = ?', (p2_nick,))
        p2_r = cursor.fetchone()[0]
        conn.close()

        emit('match_over', {'result': 'tie', 'new_rating': p1_r, 'change': '0', 'scores': game['scores'],
                            'msg': 'Время вышло! Ничья.'}, room=p1_sid)
        emit('match_over', {'result': 'tie', 'new_rating': p2_r, 'change': '0', 'scores': game['scores'],
                            'msg': 'Время вышло! Ничья.'}, room=p2_sid)

    del active_games[room_id]


@socketio.on('surrender')
def handle_surrender():
    sid = request.sid
    for room_id, game in list(active_games.items()):
        if sid in game['players'] and not game['finished']:
            game['finished'] = True
            loser_sid, loser_nick = sid, game['players'][sid]

            winner_sid = next((s for s in game['players'] if s != sid), None)
            if not winner_sid:
                del active_games[room_id];
                return
            winner_nick = game['players'][winner_sid]

            w_rating, l_rating, change_w, change_l = apply_match_result(winner_nick, loser_nick, game['is_private'],
                                                                        game['exam_type'], game['subject'])

            emit('match_over', {'result': 'win', 'new_rating': w_rating, 'change': change_w, 'scores': game['scores'],
                                'msg': 'Противник сдался!'}, room=winner_sid)
            emit('match_over', {'result': 'lose', 'new_rating': l_rating, 'change': change_l, 'scores': game['scores'],
                                'msg': 'Вы сдались!'}, room=loser_sid)
            del active_games[room_id]
            break


@socketio.on('disconnect')
def handle_disconnect():
    global waiting_players
    sid = request.sid
    waiting_players = [p for p in waiting_players if p['sid'] != sid]

    for room_id, game in list(active_games.items()):
        if sid in game['players'] and not game['finished']:
            game['finished'] = True
            winner_sid = next((s for s in game['players'] if s != sid), None)
            if winner_sid:
                winner_nick = game['players'][winner_sid]
                w_rating, l_rating, change_w, change_l = apply_match_result(winner_nick, game['players'][sid],
                                                                            game['is_private'], game['exam_type'],
                                                                            game['subject'])
                emit('match_over',
                     {'result': 'win', 'new_rating': w_rating, 'change': change_w, 'scores': game['scores'],
                      'msg': 'Противник отключился!'}, room=winner_sid)
            del active_games[room_id]
            break


if __name__ == '__main__':
    socketio.run(app, debug=True, allow_unsafe_werkzeug=True)