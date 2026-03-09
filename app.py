from flask import Flask, render_template, redirect, request, session, send_file, flash
import sqlite3
from datetime import datetime, timedelta
from openpyxl import Workbook
from werkzeug.security import generate_password_hash, check_password_hash
import os

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "clave_segura_idisac")

# Ruta de base de datos:
# - local: usa database.db en tu carpeta
# - Render: usa la ruta que pondremos en la variable DB_PATH
DB_PATH = os.environ.get("DB_PATH", "database.db")


# ---------- Conexión ----------
def conexion():
    return sqlite3.connect(DB_PATH)


# ---------- Crear tablas ----------
def crear_tablas():
    conn = conexion()
    c = conn.cursor()

    c.execute("""
    CREATE TABLE IF NOT EXISTS usuarios(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE,
        password TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS registros(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER DEFAULT 1,
        ingreso TEXT,
        salida TEXT,
        FOREIGN KEY(user_id) REFERENCES usuarios(id)
    )
    """)

    conn.commit()
    conn.close()


crear_tablas()


# ---------- Utilidades ----------
def formatear_fecha(valor):
    if not valor or valor == "-":
        return "-"
    try:
        dt = datetime.fromisoformat(valor)
        return dt.strftime("%d/%m/%Y %I:%M %p")
    except Exception:
        return valor


def calcular_horas(user_id):
    conn = conexion()
    c = conn.cursor()
    c.execute("SELECT ingreso, salida FROM registros WHERE user_id=?", (user_id,))
    rows = c.fetchall()
    conn.close()

    total = 0
    for ingreso, salida in rows:
        if ingreso and salida:
            try:
                inicio = datetime.fromisoformat(ingreso)
                fin = datetime.fromisoformat(salida)
                total += (fin - inicio).total_seconds() / 3600
            except Exception:
                continue

    return round(total, 2)


def horas_semana_actual(user_id):
    conn = conexion()
    c = conn.cursor()

    query = """
    SELECT 
        strftime('%w', ingreso) as dia_num,
        SUM((julianday(salida)-julianday(ingreso))*24) as horas,
        MIN(ingreso) as ingreso
    FROM registros
    WHERE salida IS NOT NULL
      AND user_id=?
      AND strftime('%W', ingreso)=strftime('%W','now','localtime')
      AND strftime('%Y', ingreso)=strftime('%Y','now','localtime')
    GROUP BY dia_num
    """

    c.execute(query, (user_id,))
    rows = c.fetchall()
    conn.close()

    dias_map = {
        "1": "Lunes",
        "2": "Martes",
        "3": "Miércoles",
        "4": "Jueves",
        "5": "Viernes"
    }

    resultado = []
    for dia_num, horas, ingreso in rows:
        dia_num = str(dia_num)
        if dia_num in dias_map:
            resultado.append({
                "dia_num": dia_num,
                "horas": round(float(horas), 2) if horas else 0,
                "ingreso": ingreso,
                "dia": dias_map[dia_num]
            })

    return resultado


def estadisticas(user_id):
    datos = horas_semana_actual(user_id)
    if not datos:
        return 0, 0, 0

    horas = [fila["horas"] for fila in datos]
    promedio = round(sum(horas) / len(horas), 2)
    maximo = round(max(horas), 2)
    dias = len(horas)

    return promedio, maximo, dias


def obtener_registros_dashboard(user_id):
    conn = conexion()
    c = conn.cursor()
    c.execute("SELECT * FROM registros WHERE user_id=? ORDER BY id DESC", (user_id,))
    registros_raw = c.fetchall()
    conn.close()

    registros = []

    for r in registros_raw:
        horas_registro = "-"
        estado = "abierto"

        if r[2] and r[3]:
            try:
                inicio = datetime.fromisoformat(r[2])
                fin = datetime.fromisoformat(r[3])
                horas_num = round((fin - inicio).total_seconds() / 3600, 2)
                horas_registro = f"{horas_num} h"

                if horas_num >= 8:
                    estado = "completo"
                elif horas_num > 0:
                    estado = "parcial"
            except Exception:
                horas_registro = "-"
                estado = "error"

        registros.append({
            "id": r[0],
            "user_id": r[1],
            "ingreso": formatear_fecha(r[2]),
            "salida": formatear_fecha(r[3]) if r[3] else "-",
            "horas": horas_registro,
            "estado": estado
        })

    return registros


# ---------- Signup ----------
@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"].strip()

        if not username or not password:
            flash("Completa todos los campos.", "error")
            return render_template("signup.html")

        if len(password) < 4:
            flash("La contraseña debe tener al menos 4 caracteres.", "warning")
            return render_template("signup.html")

        hash_pw = generate_password_hash(password)

        try:
            conn = conexion()
            c = conn.cursor()
            c.execute(
                "INSERT INTO usuarios(username,password) VALUES(?,?)",
                (username, hash_pw)
            )
            conn.commit()
            conn.close()

            flash("Cuenta creada correctamente. Ahora inicia sesión.", "success")
            return redirect("/login")

        except sqlite3.IntegrityError:
            flash("Ese usuario ya existe. Prueba con otro nombre.", "error")
            return render_template("signup.html")

    return render_template("signup.html")


# ---------- Login ----------
@app.route("/", methods=["GET", "POST"])
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"].strip()

        if not username or not password:
            flash("Ingresa usuario y contraseña.", "error")
            return render_template("login.html")

        conn = conexion()
        c = conn.cursor()
        c.execute("SELECT * FROM usuarios WHERE username=?", (username,))
        user = c.fetchone()
        conn.close()

        if user and check_password_hash(user[2], password):
            session["user_id"] = user[0]
            session["username"] = user[1]
            flash("Bienvenido de nuevo.", "success")
            return redirect("/dashboard")
        else:
            flash("Usuario o contraseña incorrectos.", "error")
            return render_template("login.html")

    return render_template("login.html")


# ---------- Dashboard ----------
@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        flash("Primero inicia sesión para continuar.", "warning")
        return redirect("/login")

    user_id = session["user_id"]

    registros = obtener_registros_dashboard(user_id)
    horas = calcular_horas(user_id)
    progreso = min((horas / 30) * 100, 100)

    df_dia = horas_semana_actual(user_id)
    dias_semana = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"]

    if df_dia:
        horas_map = {fila["dia"]: fila["horas"] for fila in df_dia}
    else:
        horas_map = {}

    horas_dia = [round(horas_map.get(dia, 0), 2) for dia in dias_semana]

    promedio, maximo, dias_trabajados = estadisticas(user_id)

    calendario = {}
    today = datetime.now()
    inicio_semana = today - timedelta(days=today.weekday())

    for i in range(5):
        dia = inicio_semana + timedelta(days=i)
        calendario[dia.strftime("%Y-%m-%d")] = 0

    for row in df_dia:
        fecha = row["ingreso"][:10]
        if fecha in calendario:
            calendario[fecha] += row["horas"]

    return render_template(
        "dashboard.html",
        registros=registros,
        horas=horas,
        progreso=progreso,
        dias=dias_semana,
        horas_dia=horas_dia,
        promedio=promedio,
        maximo=maximo,
        dias_trabajados=dias_trabajados,
        calendario=calendario
    )


# ---------- Ingreso ----------
@app.route("/ingreso")
def ingreso():
    if "user_id" not in session:
        flash("Primero inicia sesión.", "warning")
        return redirect("/login")

    conn = conexion()
    c = conn.cursor()

    c.execute(
        "SELECT id FROM registros WHERE salida IS NULL AND user_id=? ORDER BY id DESC LIMIT 1",
        (session["user_id"],)
    )
    abierto = c.fetchone()

    if abierto:
        conn.close()
        flash("Ya tienes un ingreso abierto. Registra primero la salida.", "warning")
        return redirect("/dashboard")

    ahora = datetime.now().isoformat()
    c.execute(
        "INSERT INTO registros(user_id, ingreso) VALUES(?, ?)",
        (session["user_id"], ahora)
    )
    conn.commit()
    conn.close()

    flash("Ingreso registrado correctamente.", "success")
    return redirect("/dashboard")


# ---------- Salida ----------
@app.route("/salida")
def salida():
    if "user_id" not in session:
        flash("Primero inicia sesión.", "warning")
        return redirect("/login")

    conn = conexion()
    c = conn.cursor()
    c.execute(
        "SELECT id FROM registros WHERE salida IS NULL AND user_id=? ORDER BY id DESC LIMIT 1",
        (session["user_id"],)
    )
    registro = c.fetchone()

    if registro:
        ahora = datetime.now().isoformat()
        c.execute("UPDATE registros SET salida=? WHERE id=?", (ahora, registro[0]))
        flash("Salida registrada correctamente.", "success")
    else:
        flash("No hay un ingreso abierto para cerrar.", "warning")

    conn.commit()
    conn.close()
    return redirect("/dashboard")


# ---------- Exportar Excel ----------
@app.route("/exportar")
def exportar():
    if "user_id" not in session:
        flash("Primero inicia sesión.", "warning")
        return redirect("/login")

    conn = conexion()
    c = conn.cursor()
    c.execute(
        "SELECT id, user_id, ingreso, salida FROM registros WHERE user_id=?",
        (session["user_id"],)
    )
    rows = c.fetchall()
    conn.close()

    archivo = "horas.xlsx"

    wb = Workbook()
    ws = wb.active
    ws.title = "Registros"

    ws.append(["id", "user_id", "ingreso", "salida"])

    for row in rows:
        fila = list(row)
        fila[2] = formatear_fecha(fila[2])
        fila[3] = formatear_fecha(fila[3]) if fila[3] else "-"
        ws.append(fila)

    wb.save(archivo)

    return send_file(archivo, as_attachment=True)


# ---------- Logout ----------
@app.route("/logout")
def logout():
    session.pop("user_id", None)
    session.pop("username", None)
    flash("Sesión cerrada correctamente.", "success")
    return redirect("/login")


if __name__ == "__main__":
    # Solo para local
    app.run(debug=True)