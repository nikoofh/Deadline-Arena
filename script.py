import sqlite3
import random
import re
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


def _oge_math_arith():
    op = random.choice(["+", "−"])
    if op == "+":
        a, b = random.randint(15, 99), random.randint(15, 99)
        return f"ОГЭ (математика). Вычислите: {a} + {b}.", str(a + b)
    a = random.randint(40, 99)
    b = random.randint(10, a - 1)
    return f"ОГЭ (математика). Вычислите: {a} − {b}.", str(a - b)


def _oge_math_n6_rational():
    """ОГЭ №6 — дроби / рациональные выражения (упрощённо)."""
    a, b, c = random.randint(2, 9), random.randint(2, 9), random.randint(2, 9)
    num = a * c + b
    den = b * c
    g = math.gcd(num, den)
    num, den = num // g, den // g
    return (
        f"ОГЭ (математика), задание 6. Упростите и запишите результат обыкновенной дробью a/b без пробелов: ({a}/{b}) + 1/{c}. Ответ в виде a/b.",
        f"{num}/{den}",
    )


def _oge_math_n8_quadratic():
    """ОГЭ №8 — квадратное уравнение (целые корни)."""
    x1, x2 = random.randint(1, 9), random.randint(-9, -1)
    s, pr = x1 + x2, x1 * x2
    big = max(x1, x2)
    return (
        f"ОГЭ (математика), задание 8. Корни x² − {s}x + {pr} = 0 целые. Укажите больший корень.",
        str(big),
    )


def _oge_math_n9_word():
    """ОГЭ №9 — текстовая задача (движение)."""
    v1, v2 = random.randint(40, 70), random.randint(40, 70)
    t = random.randint(2, 5)
    dist = (v1 + v2) * t
    return (
        f"ОГЭ (математика), задание 9. Из двух городов навстречу выехали автомобили со скоростями {v1} и {v2} км/ч. Через {t} ч они встретятся. Найдите расстояние между городами (км).",
        str(dist),
    )


def _oge_math_n10_geometry():
    """ОГЭ №10 — планиметрия (простейшие)."""
    if random.random() < 0.5:
        a, b, c = random.randint(3, 12), random.randint(4, 13), random.randint(5, 14)
        if a + b <= c or a + c <= b or b + c <= a:
            return _oge_math_n10_geometry()
        p = a + b + c
        return (
            f"ОГЭ (математика), задание 10. Треугольник со сторонами {a}, {b}, {c}. Найдите периметр.",
            str(p),
        )
    r = random.randint(3, 18)
    return f"ОГЭ (математика), задание 10. Окружность радиуса {r}. Длина окружности C = 2πr, π≈3.14. Найдите C (округлите до целого).", str(int(round(2 * 3.14 * r)))


def _oge_math_n12_statistics():
    """ОГЭ №12 — среднее арифметическое."""
    xs = [random.randint(2, 20) for _ in range(random.randint(4, 7))]
    avg = sum(xs) / len(xs)
    if abs(avg - round(avg)) < 1e-9:
        ans = str(int(round(avg)))
    else:
        ans = str(round(avg, 2)).rstrip("0").rstrip(".")
    return (
        f"ОГЭ (математика), задание 12. Среднее арифметическое чисел {', '.join(map(str, xs))} (целое или десятичное через точку).",
        ans,
    )


def _oge_math_n13_logic():
    """ОГЭ №13 — логика / делимость."""
    for _ in range(25):
        n = random.choice([12, 18, 24, 30, 36, 42, 48, 60])
        divs = [d for d in (2, 3, 4, 5, 6, 9, 10) if n % d == 0 and d != 7]
        if divs:
            d = random.choice(divs)
            return f"ОГЭ (математика), задание 13. Число {n} делится нацело на какое из чисел: 7 или {d}? В ответе запишите это число.", str(d)
    return _oge_math_arith()


def _oge_math_n19_coords():
    """ОГЭ №19 — координаты (расстояние)."""
    x1, y1 = random.randint(0, 8), random.randint(0, 8)
    x2, y2 = random.randint(0, 8), random.randint(0, 8)
    d2 = (x1 - x2) ** 2 + (y1 - y2) ** 2
    d = int(round(math.sqrt(d2)))
    return (
        f"ОГЭ (математика), задание 19. Расстояние между точками ({x1};{y1}) и ({x2};{y2}) на координатной плоскости (округлите до целого).",
        str(d),
    )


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


def _ege_math_n4_derivative():
    """ЕГЭ №4 — производная / исследование функции (простые многочлены)."""
    if random.random() < 0.5:
        k = random.randint(2, 9)
        x0 = random.randint(1, 6)
        return (
            f"ЕГЭ (математика), задание 4. f(x) = {k}x³. Найдите f'({x0}).",
            str(3 * k * x0 * x0),
        )
    a, b = random.randint(2, 8), random.randint(1, 8)
    x0 = random.randint(1, 5)
    return (
        f"ЕГЭ (математика), задание 4. f(x) = {a}x² + {b}x. Найдите f'({x0}).",
        str(2 * a * x0 + b),
    )


def _ege_math_n5_stereo():
    """ЕГЭ №5 — стереометрия (объёмы призм/цилиндров)."""
    if random.random() < 0.5:
        a, b, h = random.randint(2, 9), random.randint(2, 9), random.randint(2, 12)
        return (
            f"ЕГЭ (математика), задание 5. Прямоугольный параллелепипед {a}×{b}×{h}. Объём?",
            str(a * b * h),
        )
    r, h = random.randint(2, 8), random.randint(4, 14)
    return (
        f"ЕГЭ (математика), задание 5. Цилиндр: r = {r}, h = {h}, V = πr²h. π≈3.14, объём округлите до целого.",
        str(int(round(3.14 * r * r * h))),
    )


def _ege_math_n10_probability():
    """ЕГЭ №10 — вероятность."""
    if random.random() < 0.5:
        return "ЕГЭ (математика), задание 10. Бросают игральный кубик. Вероятность выпадения числа, кратного 3 (ответ дробью a/b).", "1/3"
    m, n = random.randint(1, 5), random.randint(6, 12)
    g = math.gcd(m, n)
    return (
        f"ЕГЭ (математика), задание 10. В урне {n} шаров, из них {m} белых. Вероятность вынуть белый (дробь a/b в несократимом виде).",
        f"{m//g}/{n//g}",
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
        return f"ЕГЭ (информатика), задание 4. Двоичная запись {bits} — число в десятичной СС?", str(n)
    n = random.randint(50, 400)
    h = hex(n)[2:].upper()
    return f"ЕГЭ (информатика), задание 4. Шестнадцатеричное {h} в десятичной СС?", str(n)


def _ege_inf_memory():
    pool = [
        ("ЕГЭ (информатика), задание 11. Сколько байт в 4 Кбайт?", str(4 * 1024)),
        ("ЕГЭ (информатика), задание 11. 2^16 = ?", str(65536)),
        ("ЕГЭ (информатика), задание 11. Сколько Кбайт в 1 Мбайт?", str(1024)),
    ]
    return random.choice(pool)


def _ege_inf_ip_subnet():
    """Упрощённая задача на количество адресов в маске /n для малых n."""
    host_bits = random.randint(3, 6)
    n = 32 - host_bits
    count = 2**host_bits
    return (
        f"ЕГЭ (информатика), задание 7. В IPv4 маска /{n} оставляет {host_bits} бит под хост. Сколько IP-адресов в подсети (включая сеть и broadcast)?",
        str(count),
    )


def _ege_inf_task4_numsys():
    """ЕГЭ №4 — системы счисления (упрощённые варианты)."""
    if random.random() < 0.45:
        n = random.randint(25, 200)
        b = random.choice([2, 8])
        if b == 2:
            s = bin(n)[2:]
            return f"ЕГЭ (информатика), задание 4. Переведите число {s} из двоичной СС в десятичную.", str(n)
        s = oct(n)[2:]
        return f"ЕГЭ (информатика), задание 4. Переведите число {s} из восьмеричной СС в десятичную.", str(n)
    n = random.randint(60, 500)
    h = hex(n)[2:].upper()
    return f"ЕГЭ (информатика), задание 4. Переведите число {h} из шестнадцатеричной СС в десятичную.", str(n)


def _ege_inf_task7_network():
    """ЕГЭ №7 — сети и адресация."""
    if random.random() < 0.5:
        host_bits = random.randint(4, 8)
        mask = 32 - host_bits
        usable = max(0, 2**host_bits - 2)
        return (
            f"ЕГЭ (информатика), задание 7. В подсети IPv4 с маской /{mask} сколько адресов можно назначить хостам (без адреса сети и broadcast)?",
            str(usable),
        )
    k = random.randint(5, 14)
    return (
        f"ЕГЭ (информатика), задание 7. Сколько различных значений можно закодировать {k} битами?",
        str(2**k),
    )


def _ege_inf_task11_info():
    """ЕГЭ №11 — объём информации / передача данных."""
    if random.random() < 0.5:
        w, h = random.randint(120, 640), random.randint(80, 480)
        colors = random.choice([16, 256, 65536])
        bits = int(math.log2(colors))
        raw = w * h * bits
        kb = raw // 8 // 1024
        if kb == 0:
            kb = 1
        return (
            f"ЕГЭ (информатика), задание 11. Растровое изображение {w}×{h}, палитра {colors} цветов, без сжатия. Сколько целых Кбайт занимает (округлите вниз до целого Кбайт)?",
            str(kb),
        )
    size_mb = random.randint(2, 40)
    speed = random.choice([4, 8, 16, 32])
    sec = (size_mb * 8 + speed - 1) // speed
    return (
        f"ЕГЭ (информатика), задание 11. Файл {size_mb} Мбайт передают по каналу {speed} Мбит/с (считайте 1 Мбайт = 8 Мбит). За сколько полных секунд передаётся файл?",
        str(sec),
    )


def _oge_inf_n2_logic():
    a, b = random.choice([0, 1]), random.choice([0, 1])
    op = random.choice(["∧", "∨"])
    if op == "∧":
        return f"ОГЭ (информатика), задание 2. A={a}, B={b}. Чему равно A ∧ B (0 или 1)?", str(a & b)
    return f"ОГЭ (информатика), задание 2. A={a}, B={b}. Чему равно A ∨ B (0 или 1)?", str(a | b)


def _oge_inf_n3_memory():
    n = random.randint(10, 80)
    b = math.ceil(math.log2(n)) if n > 1 else 1
    return f"ОГЭ (информатика), задание 3. Минимум сколько бит нужно для кодирования {n} различных значений?", str(b)


def _oge_inf_n7_color():
    w, h = random.randint(40, 200), random.randint(40, 200)
    colors = random.choice([8, 16, 32])
    bits = int(math.ceil(math.log2(colors)))
    total_bits = w * h * bits
    return (
        f"ОГЭ (информатика), задание 7. Изображение {w}×{h} пикселей, {colors} цветов (минимум бит на пиксель). Сколько бит нужно без сжатия?",
        str(total_bits),
    )


# Фото заданий ЕГЭ/ОГЭ (информатика): файл в static/exam_inf/, проверенный ответ
_IMG = "c__Users_ask20_AppData_Roaming_Cursor_User_workspaceStorage_a6d3809320df5ab1a3eafd5256f589a0_images_image"
EGE_INF_IMAGES = [
    (f"{_IMG}-36c6fc3d-9961-4600-9d9d-df41fa04bd20.png", "26"),
    (f"{_IMG}-fad9e8b3-ae25-4b45-978b-cd563988faf0.png", "8"),
    (f"{_IMG}-df9f446c-cf26-421a-b482-f39a66278346.png", "22"),
    (f"{_IMG}-fce33630-9369-487c-a7b8-5449cfaaee49.png", "22"),
    (f"{_IMG}-06494b0e-0708-4b5a-9dbd-dae0ba1ddb35.png", "20"),
    (f"{_IMG}-b871d04e-fae5-4fe0-b582-5daf58fa056f.png", "15"),
    (f"{_IMG}-06c4c6f5-d477-4c27-8385-477a8b03221b.png", "6"),
    (f"{_IMG}-db8765de-206d-475a-8327-27324f0eea5a.png", "67"),
    (f"{_IMG}-a9a9058a-42d4-4ea8-aa8d-502791205a6d.png", "13"),
    (f"{_IMG}-3c742cf1-4f70-4f9a-8eb9-4153e2fd8a6f.png", "8"),
]
# (файл, ответ, номер задания ОГЭ по подписи)
OGE_INF_IMAGE_ROWS = [
    (f"{_IMG}-ba3bf1ed-96ec-4ccb-a92b-9ed953bb1302.png", "6", "1"),
    (f"{_IMG}-02663b72-58d7-486e-890e-7e4732b1c15c.png", "9", "1"),
    (f"{_IMG}-108bb6e3-e375-4765-8599-9e2db2454b15.png", "6", "1"),
    (f"{_IMG}-2f2538a5-8eec-4b1b-a324-83ad6f57c99b.png", "10", "1"),
    (f"{_IMG}-525dfa6e-9fdb-4a93-8ce7-e342aa0e190d.png", "10", "1"),
    (f"{_IMG}-626250a8-0c62-49d4-853b-c35caabea395.png", "5", "10"),
    (f"{_IMG}-2faa52eb-6482-441b-94ac-caa5c72ae920.png", "16", "10"),
    (f"{_IMG}-5b6a7257-a6bd-4eef-80dd-23e8807c90af.png", "32", "10"),
    (f"{_IMG}-0e416154-e607-40aa-aadf-5487a0345824.png", "15", "10"),
    (f"{_IMG}-2d0bdb93-aeca-4736-b924-24128bd64d40.png", "10", "10"),
    (f"{_IMG}-291ed15c-5ab9-40e8-b65d-f205e8e1e46f.png", "21", "10"),
    (f"{_IMG}-90641ddc-6b51-4b9f-a1a0-7b484b0cad33.png", "4", "10"),
    (f"{_IMG}-23cdaccc-a640-4d18-8cec-86959ddcee83.png", "10", "10"),
    (f"{_IMG}-d86fb451-f342-454f-b3d3-9210f0881bce.png", "9", "10"),
    (f"{_IMG}-b2fc16af-17c2-4674-9a65-1ce384538a6a.png", "11", "10"),
]


def task_fingerprint(q):
    m = re.search(r"/static/exam_inf/([^\"\\s>]+)", q)
    if m:
        return "img:" + m.group(1)
    return "txt:" + str(hash(q))


def _ege_inf_image():
    fn, ans = random.choice(EGE_INF_IMAGES)
    q = (
        '<div class="task-with-img">'
        "<p>ЕГЭ (информатика). Решите задачу по рисунку и таблице. Ответ — число или строка без пробелов, как в бланке.</p>"
        f'<img src="/static/exam_inf/{fn}" alt="">'
        "</div>"
    )
    return q, ans


def _oge_inf_image():
    fn, ans, num = random.choice(OGE_INF_IMAGE_ROWS)
    q = (
        '<div class="task-with-img">'
        f"<p>ОГЭ (информатика), задание {num}. Решите по рисунку. Ответ — целое число (без пробелов).</p>"
        f'<img src="/static/exam_inf/{fn}" alt="">'
        "</div>"
    )
    return q, ans


def _oge_inf_n1_bin_dec():
    q, a = _oge_inf_bin_dec()
    return "ОГЭ (информатика), задание 1. " + q.split(".", 1)[-1].strip(), a


def _oge_inf_n1_dec_bin():
    q, a = _oge_inf_dec_bin()
    return "ОГЭ (информатика), задание 1. " + q.split(".", 1)[-1].strip(), a


def get_task(exam_type, subject, avoid_fingerprints=None):
    if subject == "math":
        if exam_type == "ege":
            pool = [
                _ege_math_n4_derivative,
                _ege_math_n5_stereo,
                _ege_math_n10_probability,
                _ege_math_power,
                _ege_math_log2,
                _ege_math_vieta,
                _ege_math_derivative,
                _ege_math_comb,
                _ege_math_progression,
                _oge_math_arith,
            ]
            w = [4, 4, 4, 2, 2, 2, 2, 2, 2, 1]
            return random.choices(pool, weights=w, k=1)[0]()
        pool = [
            _oge_math_n6_rational,
            _oge_math_n8_quadratic,
            _oge_math_n9_word,
            _oge_math_n10_geometry,
            _oge_math_n12_statistics,
            _oge_math_n13_logic,
            _oge_math_n19_coords,
            _oge_math_linear,
            _oge_math_area,
            _oge_math_percent_of,
            _oge_math_discount,
            _oge_math_arith,
        ]
        w = [3, 3, 3, 3, 2, 2, 2, 2, 2, 2, 2, 2]
        return random.choices(pool, weights=w, k=1)[0]()
    if exam_type == "ege":
        pool = [
            _ege_inf_image,
            _ege_inf_task4_numsys,
            _ege_inf_task7_network,
            _ege_inf_task11_info,
            _ege_inf_bin_hex,
            _ege_inf_memory,
            _ege_inf_ip_subnet,
        ]
        weights = [9, 4, 4, 4, 2, 1, 2]
        for _ in range(55):
            fn = random.choices(pool, weights=weights, k=1)[0]
            q, a = fn()
            if avoid_fingerprints is None or task_fingerprint(q) not in avoid_fingerprints:
                return q, a
        return q, a
    pool = [
        _oge_inf_image,
        _oge_inf_n1_bin_dec,
        _oge_inf_n1_dec_bin,
        _oge_inf_n2_logic,
        _oge_inf_n3_memory,
        _oge_inf_n7_color,
        _oge_inf_memory_bits,
        _oge_inf_logic,
        _oge_inf_static,
    ]
    weights = [14, 2, 2, 2, 2, 2, 2, 1, 1]
    for _ in range(55):
        fn = random.choices(pool, weights=weights, k=1)[0]
        q, a = fn()
        if avoid_fingerprints is None or task_fingerprint(q) not in avoid_fingerprints:
            return q, a
    return q, a


def pick_game_task(game):
    """Новый вопрос: сброс голосов за пропуск; для инф. — не повторять задания подряд."""
    game["skip_votes"] = set()
    ex, sb = game["exam_type"], game["subject"]
    if sb != "inf":
        return get_task(ex, sb, None)
    hist = game.setdefault("task_fp_history", set())
    q, a = get_task(ex, sb, hist)
    hist.add(task_fingerprint(q))
    return q, a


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
    q, a = get_task(exam, subj, None)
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

        active_games[room_id] = {
            'finished': False, 'is_private': False, 'game_mode': 'classic', 'target_score': 3,
            'exam_type': exam_type, 'subject': subject,
            'current_answer': '',
            'scores': {p1['nickname']: 0, p2['nickname']: 0},
            'players': {p1['sid']: p1['nickname'], p2['sid']: p2['nickname']}
        }
        task_q, task_a = pick_game_task(active_games[room_id])
        active_games[room_id]['current_answer'] = task_a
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
    base_time = 120 if exam_type == 'ege' else 60

    active_games[game_room_id] = {
        'finished': False, 'is_private': True, 'game_mode': mode, 'target_score': target,
        'round_time': base_time if mode == 'survival' else 600,
        'exam_type': exam_type, 'subject': subject,
        'current_answer': '',
        'scores': {p1['nickname']: 0, p2['nickname']: 0},
        'players': {p1['sid']: p1['nickname'], p2['sid']: p2['nickname']}
    }
    task_q, task_a = pick_game_task(active_games[game_room_id])
    active_games[game_room_id]['current_answer'] = task_a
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
            new_q, new_a = pick_game_task(game)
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
                new_q, new_a = pick_game_task(game)
                game['current_answer'] = new_a
                emit('next_round', {'scores': game['scores'], 'task': new_q}, room=room_id)
    else:
        emit('wrong_answer', room=request.sid)


@socketio.on('vote_skip')
def handle_vote_skip(data):
    room_id, nickname = data.get('room'), (data.get('nickname') or '').strip()
    if not room_id or not nickname or room_id not in active_games:
        return
    game = active_games[room_id]
    if game['finished'] or nickname not in game['scores']:
        return
    game.setdefault('skip_votes', set()).add(nickname)
    need = len(game['scores'])
    emit('skip_vote_update', {'voted': list(game['skip_votes']), 'need': need}, room=room_id)
    if len(game['skip_votes']) >= need:
        new_q, new_a = pick_game_task(game)
        game['current_answer'] = new_a
        payload = {'scores': game['scores'], 'task': new_q, 'skipped': True}
        if game['game_mode'] == 'survival':
            payload['round_time'] = game['round_time']
        emit('next_round', payload, room=room_id)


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