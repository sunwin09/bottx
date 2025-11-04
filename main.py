# main.py
import os
import discord
from discord.ext import commands
import asyncio
import json
import random
import math
import time
import requests
import base64
from flask import Flask, request, jsonify
from threading import Thread
from datetime import datetime

# ----------------- CONFIG -----------------
DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
REPO = "trangiahuyhackerlo-source/botx"  # THAY TÊN REPO
CHANNEL_ID = 1434484448354635776  # THAY ID KÊNH
ADMIN_IDS = [1279324001180844085]  # THÊM ID ADMIN VÀO ĐÂY
DATA_DIR = "data"
API_PORT = int(os.getenv("PORT", 10000))

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix='!', intents=intents, help_command=None)
app = Flask(__name__)

# ----------------- GITHUB SYNC -----------------
def path(file): return f"{DATA_DIR}/{file}"
def load(file, default=None):
    try:
        with open(path(file), 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return default() if callable(default) else default

def save(file, data):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(path(file), 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

def github_sync(file, to_github=True):
    url = f"https://api.github.com/repos/{REPO}/contents/{path(file)}?ref=main"
    headers = {"Authorization": f"token {GITHUB_TOKEN}", "Accept": "application/vnd.github.v3+json"}
    if to_github:
        content = base64.b64encode(json.dumps(load(file), ensure_ascii=False).encode()).decode()
        sha = requests.get(url, headers=headers).json().get("sha")
        data = {"message": f"Update {file}", "content": content, "branch": "main"}
        if sha: data["sha"] = sha
        requests.put(url, json=data, headers=headers)
    else:
        r = requests.get(url, headers=headers)
        if r.status_code == 200:
            content = base64.b64decode(r.json()["content"]).decode()
            save(file, json.loads(content))

# Khởi tạo file
for f, default in [
    ("balances.json", dict),
    ("history.json", list),
    ("forced.json", dict),
    ("patterns.json", lambda: {"cur": "random", "cnt": 0}),
    ("win_streaks.json", dict),
    ("daily.json", dict)
]:
    if not os.path.exists(path(f)):
        save(f, default() if callable(default) else default)
    github_sync(f, False)

# ----------------- THUẬT TOÁN KẾT QUẢ -----------------
def get_result():
    forced = load("forced.json").get("numbers")
    if forced and len(forced) == 3 and all(1 <= x <= 6 for x in forced):
        save("forced.json", {})
        github_sync("forced.json", True)
        return forced

    patterns = load("patterns.json")
    if patterns["cnt"] >= random.randint(3, 9):
        patterns["cur"] = random.choice(["bệt_tài", "bệt_xỉu", "1-1", "2-2", "1-2-1", "đảo"])
        patterns["cnt"] = 0
    patterns["cnt"] += 1
    save("patterns.json", patterns)
    github_sync("patterns.json", True)

    last = load("history.json")[-1]["kind"] if load("history.json") else None
    kind = {
        "bệt_tài": "duong", "bệt_xỉu": "am",
        "1-1": "am" if last == "duong" else "duong",
        "2-2": "am" if last == "duong" else "duong",
        "1-2-1": ["duong","am","am","duong"][patterns["cnt"]%4],
        "đảo": "am" if last == "duong" else "duong"
    }.get(patterns["cur"], random.choice(["duong", "am"]))

    total = random.randint(11,18) if kind == "duong" else random.randint(3,10)
    while True:
        n = [random.randint(1,6) for _ in range(3)]
        if sum(n) == total: return n

# ----------------- DAILY -----------------
@bot.command()
async def daily(ctx):
    uid = str(ctx.author.id)
    daily = load("daily.json")
    today = datetime.now().strftime("%Y-%m-%d")
    if daily.get(uid) == today:
        return await ctx.send("Bạn đã nhận hôm nay rồi!")
    amount = random.randint(20000, 100000)
    bal = load("balances.json")
    bal[uid] = bal.get(uid, 0) + amount
    save("balances.json", bal)
    github_sync("balances.json", True)
    daily[uid] = today
    save("daily.json", daily)
    github_sync("daily.json", True)
    await ctx.send(f"Nhận **{amount:,} VNĐ** hàng ngày!")

# ----------------- PREDICT (ADMIN ONLY) -----------------
@bot.command()
async def predict(ctx):
    if ctx.author.id not in ADMIN_IDS:
        return await ctx.send("Bạn không có quyền!")
    hist = load("history.json")[-15:]
    if len(hist) < 5:
        return await ctx.send("Chưa đủ dữ liệu.")
    tai = sum(1 for h in hist if h["kind"] == "duong")
    xiu = len(hist) - tai
    last3 = [h["kind"] for h in hist[-3:]]
    cau = "".join("Black Circle" if h["total"]>=11 else "White Circle" for h in hist[::-1])
    
    pred = "XỈU" if last3 == ["duong"]*3 else "TÀI" if last3 == ["am"]*3 else "TÀI" if tai > xiu*1.5 else "XỈU"
    prob = 88 if last3 in ([["duong"]*3, ["am"]*3]) else 80 if tai > xiu*1.5 else 50
    
    embed = discord.Embed(title="PREDICT", color=0x00ff00)
    embed.add_field(name="Cầu", value=f"`{cau}`", inline=False)
    embed.add_field(name="DỰ ĐOÁN", value=f"**{pred}** ({prob}%)", inline=False)
    await ctx.send(embed=embed)

# ----------------- API -----------------
@app.route("/api/force", methods=["POST"])
def force():
    if request.headers.get("Authorization") != f"Bearer {GITHUB_TOKEN}":
        return jsonify({"error": "Unauthorized"}), 401
    nums = request.json.get("numbers")
    if nums and len(nums) == 3 and all(1 <= x <= 6 for x in nums):
        save("forced.json", {"numbers": nums})
        github_sync("forced.json", True)
        return jsonify({"success": True})
    return jsonify({"error": "Invalid"}), 400

# ----------------- GAME LOOP -----------------
async def game_loop():
    channel = bot.get_channel(CHANNEL_ID)
    while True:
        game = type('g', (), {"bets": {}, "totals": {"duong":0,"am":0}, "remaining":60, "accepting":True, "result":"Đang quay..."})()
        msg = await channel.send(embed=embed(True), view=view())
        for s in range(60, 0, -1):
            game.remaining = s
            game.accepting = s > 8
            await msg.edit(embed=embed(True), view=view() if game.accepting else None)
            await asyncio.sleep(1)

        nums = get_result()
        total = sum(nums)
        kind = "duong" if total >= 11 else "am"
        jackpot = nums in [[1,1,1], [6,6,6]]

        if jackpot:
            await channel.send(embed=discord.Embed(title="NỔ HŨ!", color=0xFFD700).set_image(url="https://i.imgur.com/J7k5mX2.jpg"))

        for uid, b in game.bets.items():
            won = (b["choice"] == kind) or jackpot
            bal = load("balances.json")
            amt = b["amount"]
            if won:
                mult = 50 if jackpot else (20 if total in (3,18) else 1.98)
                win = amt + math.floor(amt * (mult - 1))
                bal[uid] = bal.get(uid, 0) + win
                await channel.send(f"<@{uid}> THẮNG +{win:,} VNĐ!")
            else:
                await channel.send(f"<@{uid}> THUA -{amt:,} VNĐ!")
            save("balances.json", bal)
            github_sync("balances.json", True)

        hist = load("history.json")
        hist.append({"numbers": nums, "total": total, "jackpot": jackpot, "kind": kind, "time": int(time.time())})
        save("history.json", hist[-20:])
        github_sync("history.json", True)

        for s in range(10, 0, -1):
            await msg.edit(embed=embed(False, s==1))
            await asyncio.sleep(1)
        await msg.delete()

def embed(playing, end=False):
    e = discord.Embed(color=0x00ff00 if playing else 0xff4500)
    e.set_image(url="https://i.imgur.com/7kL9vN4.png" if playing else "https:// insecurity.i.imgur.com/8mN2xY1.jpg")
    cau = "".join("Black Circle" if h["total"]>=11 else "White Circle" for h in load("history.json")[-30:][::-1])
    e.description = f"**Cầu:** `{cau}`\nTÀI Black Circle | XỈU White Circle\n\nCƯỢC NGAY!" if playing else ("**Phiên mới...**" if end else "")
    return e

def view():
    if not game.accepting: return None
    view = discord.ui.View(timeout=None)
    # Thêm button + modal cược ở đây
    return view

# ----------------- START -----------------
@bot.event
async def on_ready():
    print(f"{bot.user} sẵn sàng!")
    bot.loop.create_task(game_loop())

Thread(target=lambda: app.run(host="0.0.0.0", port=API_PORT)).start()
bot.run(DISCORD_TOKEN)