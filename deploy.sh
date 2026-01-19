#!/bin/bash

# Xatolik bo'lsa skriptni darhol to'xtatish (Mas'uliyatli rejim)
set -e

# --- SOZLAMALAR ---
SERVICE_NAME="sslbot"
INSTALL_DIR="/opt/sslcheck"
PYTHON_EXEC="python3"

# --- RANGALAR ---
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# 1. ROOT HUQUQINI TEKSHIRISH
if [ "$EUID" -ne 0 ]; then
  echo -e "${RED}❌ Xatolik: Bu skript root huquqi bilan ishga tushirilishi shart.${NC}"
  echo "Iltimos, 'sudo ./deploy.sh' deb yozing."
  exit 1
fi

echo -e "${GREEN}=== PROFESSIONAL DEPLOY BOSHLANDI: ${SERVICE_NAME} ===${NC}"

# 2. MA'LUMOTLARNI SO'RASH (INTERAKTIV)
echo -e "${BLUE}Iltimos, kerakli ma'lumotlarni kiriting:${NC}"

# GitHub Linkni so'rash
while [[ -z "$REPO_URL" ]]; do
    read -p "🔗 GitHub Repo Linkini kiriting (masalan, https://github.com/user/repo.git): " REPO_URL
    if [[ -z "$REPO_URL" ]]; then echo -e "${RED}Link bo'sh bo'lishi mumkin emas!${NC}"; fi
done

# Bot Tokenini so'rash (kiritayotganda ko'rinmaydi - xavfsizlik uchun -s)
while [[ -z "$INPUT_TOKEN" ]]; do
    read -s -p "🔑 Bot Tokenini kiriting: " INPUT_TOKEN
    echo "" # Yangi qator
    if [[ -z "$INPUT_TOKEN" ]]; then echo -e "${RED}Token bo'sh bo'lishi mumkin emas!${NC}"; fi
done

echo -e "${GREEN}Ma'lumotlar qabul qilindi. O'rnatish boshlanmoqda...${NC}"

# 3. TIZIM KUTUBXONALARINI YANGILASH
echo -e "${YELLOW}[1/7] Tizim paketlari tekshirilmoqda...${NC}"
apt-get update -qq
apt-get install -y python3-venv python3-pip git -qq

# 4. GIT CLONE YOKI PULL
echo -e "${YELLOW}[2/7] Loyiha fayllari yuklanmoqda...${NC}"

# Agar papka bo'lsa, ichidagi git config to'g'riligini tekshiramiz yoki tozalab tashlaymiz
if [ -d "$INSTALL_DIR" ]; then
    echo "Papka mavjud. Eskisini o'chirib, yangitdan klonlash xavfsizroq..."
    rm -rf "$INSTALL_DIR"
fi

git clone "$REPO_URL" "$INSTALL_DIR"
cd "$INSTALL_DIR"

# 5. VIRTUAL MUHIT (VENV)
echo -e "${YELLOW}[3/7] Virtual muhit yaratilmoqda...${NC}"
$PYTHON_EXEC -m venv venv

# 6. REQUIREMENTS O'RNATISH
echo -e "${YELLOW}[4/7] Python kutubxonalari o'rnatilmoqda...${NC}"
source venv/bin/activate
pip install --upgrade pip -q
if [ -f "requirements.txt" ]; then
    pip install -r requirements.txt -q
else
    echo -e "${RED}❌ Xatolik: requirements.txt repozitoriy ichida topilmadi!${NC}"
    exit 1
fi
deactivate

# 7. TOKENNI XAVFSIZ SAQLASH (.env)
echo -e "${YELLOW}[5/7] Maxfiy konfiguratsiya (.env) yaratilmoqda...${NC}"
ENV_FILE="$INSTALL_DIR/.env"

# Tokenni faylga yozamiz
echo "BOT_TOKEN=$INPUT_TOKEN" > "$ENV_FILE"

# Fayl ruxsatini o'zgartiramiz (faqat root o'qiy olsin - chmod 600)
chmod 600 "$ENV_FILE"
echo -e "${GREEN}Token xavfsiz saqlandi.${NC}"

# 8. SYSTEMD XIZMATINI YARATISH
echo -e "${YELLOW}[6/7] Systemd xizmati sozlanmoqda...${NC}"

SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"

cat <<EOF > $SERVICE_FILE
[Unit]
Description=Telegram SSL Monitoring Bot
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=$INSTALL_DIR
# Environment faylini ko'rsatamiz
EnvironmentFile=$INSTALL_DIR/.env
ExecStart=$INSTALL_DIR/venv/bin/python main.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

# 9. ISHGA TUSHIRISH
echo -e "${YELLOW}[7/7] Xizmat ishga tushirilmoqda...${NC}"
systemctl daemon-reload
systemctl enable $SERVICE_NAME
systemctl restart $SERVICE_NAME

# 10. HISOBOT
echo -e "${GREEN}==========================================${NC}"
echo -e "${GREEN}   ✅ DEPLOY MUVAFFAQIYATLI YAKUNLANDI   ${NC}"
echo -e "${GREEN}==========================================${NC}"
echo -e "📂 Manzil:      $INSTALL_DIR"
echo -e "🔒 Env fayl:    $INSTALL_DIR/.env (chmod 600)"
echo -e "⚙️  Servis:      $SERVICE_NAME"
echo ""
echo -e "${BLUE}Xizmat holati:${NC}"
if systemctl is-active --quiet $SERVICE_NAME; then
    echo -e "${GREEN}ACTIVE (Ishlayapti)${NC}"
else
    echo -e "${RED}INACTIVE (Ishlamayapti - Loglarni tekshiring)${NC}"
fi

echo ""
echo -e "Loglarni ko'rish uchun: ${YELLOW}journalctl -u $SERVICE_NAME -f${NC}"