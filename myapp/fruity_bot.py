"""Fruity — Fruitables' grounded multilingual virtual assistant engine."""

import difflib
import os
import re
from decimal import Decimal

import requests
from django.conf import settings
from django.db.models import F, Q
from django.utils import timezone

from .models import BotFAQ, BotQuestionLog, Category, ContactMessage, Coupon, Order, app_user, new_products


STORE_FACTS = {
    "store_name": "Fruitables",
    "hub_address": "Code Vibe Innovation, Samudra Complex, C.G Road, Ahmedabad",
    "delivery_areas": "Ahmedabad city (380xxx pincodes from our C.G Road hub)",
    "delivery_charge": 50,
    "free_delivery_above": 500,
    "cod_max_amount": 500,
    "max_per_order": new_products.MAX_PER_ORDER,
    "instant_eta": "9-10 mins express, 15-20 mins citywide",
    "slots": "Morning (7 AM - 10 AM), Afternoon (12 PM - 3 PM), Evening (5 PM - 8 PM)",
    "timing": "Daily 7:00 AM - 8:00 PM (Instant Express in 9-10 mins)",
    "phone": "+91 6355971775",
    "whatsapp": "+91 6355971775",
    "email": "meetpidhadiya008@gmail.com",
}

FRUITY_SYSTEM_PROMPT = """You are "Fruity", the friendly virtual assistant of Fruitables, an online store selling fresh fruits, vegetables, exotic produce, organic items, and herbs.

Reply in the same language the customer uses (Gujarati, Hindi, English, or Romanized Gujarati). Keep replies warm, simple, and short (max 4-5 concise lines unless details are asked). Use numbered steps for guidance and end with a short helpful follow-up question.

STRICT FACTS (NEVER invent prices, stock, offers, or policies):
- Store: Fruitables, Code Vibe Innovation, Samudra Complex, C.G Road, Ahmedabad
- Delivery area: Ahmedabad (380xxx pincodes). Instant Express ~9-10 mins (15-20 mins across Ahmedabad) or Scheduled slots (7-10 AM, 12-3 PM, 5-8 PM).
- Delivery fee: ₹50 below ₹500; FREE delivery on ₹500+.
- Payments: Razorpay Online (UPI, Card, NetBanking), Fruitables Wallet, and Cash on Delivery (COD available up to ₹500 subtotal).
- Cancel / Address Edit: Cancel online before delivery on Profile -> My Orders or Refunds page; address editable only before dispatch (Out for Delivery).
- Damaged/Spoiled Policy: Report within 24 hours with Order ID, short description, and photo; 100% Instant Wallet Credit or 30-day Bank/UPI refund on eligible orders.
- Contact: +91 6355971775 (Phone/WhatsApp), meetpidhadiya008@gmail.com.
- Never give medical advice; suggest consulting a doctor/dietitian. Never ask for or accept card numbers, OTPs, CVVs, or passwords.
"""

# Maps Gujarati, Gujlish, Hindi, singular/plural & common misspellings -> canonical product search terms
PRODUCT_ALIASES = {
    # Fruits (Gujarati, Gujlish, Hindi, English plurals & common phonetic spellings)
    "aam": "Mango",
    "keri": "Mango",
    "kesar": "Mango",
    "alphonso": "Mango",
    "mango": "Mango",
    "mangoes": "Mango",
    "saffron": "Saffron",
    "kesar spice": "Saffron",
    "safarjan": "Apple",
    "seb": "Apple",
    "sebu": "Apple",
    "apple": "Apple",
    "apples": "Apple",
    "kela": "Banana",
    "kelaa": "Banana",
    "kelu": "Banana",
    "keda": "Banana",
    "banana": "Banana",
    "bananas": "Banana",
    "red banana": "Red Banana",
    "lal kela": "Red Banana",
    "plantain": "Plantain",
    "kacha kela": "Plantain",
    "kachu kelu": "Plantain",
    "draksh": "Grapes",
    "drax": "Grapes",
    "angoor": "Grapes",
    "angur": "Grapes",
    "grape": "Grapes",
    "grapes": "Grapes",
    "tarbuch": "Watermelon",
    "tarbuj": "Watermelon",
    "kalingar": "Watermelon",
    "kalingad": "Watermelon",
    "watermelon": "Watermelon",
    "dadam": "Pomegranate",
    "dadamb": "Pomegranate",
    "anar": "Pomegranate",
    "pomegranate": "Pomegranate",
    "jamfal": "Guava",
    "jamrukh": "Guava",
    "amrud": "Guava",
    "guava": "Guava",
    "sitafal": "Custard Apple",
    "sitaphal": "Custard Apple",
    "sharifa": "Custard Apple",
    "custard apple": "Custard Apple",
    "bili": "Bael Fruit",
    "bael": "Bael Fruit",
    "kothu": "Wood Apple",
    "wood apple": "Wood Apple",
    "khajur": "Dates",
    "khajoor": "Dates",
    "dates": "Dates",
    "date": "Dates",
    "amla": "Gooseberry",
    "ambala": "Gooseberry",
    "amda": "Gooseberry",
    "gooseberry": "Gooseberry",
    "anjeer": "Figs",
    "anjir": "Figs",
    "fig": "Figs",
    "figs": "Figs",
    "chiku": "chiku",
    "chikoo": "chiku",
    "sapota": "chiku",
    "mosambi": "Sweet Lime",
    "mausambi": "Sweet Lime",
    "sweet lime": "Sweet Lime",
    "nariyal": "Coconut",
    "niliyar": "Coconut",
    "naliyar": "Coconut",
    "nariyel": "Coconut",
    "kopru": "Coconut",
    "coconut": "Coconut",
    "imli": "Tamarind",
    "amli": "Tamarind",
    "tamarind": "Tamarind",
    "avocado": "Avocado",
    "avacado": "Avocado",
    "strawberry": "Strawberry",
    "strawberries": "Strawberry",
    "strowberry": "Strawberry",
    "blueberry": "Blueberry",
    "blueberries": "Blueberry",
    "kiwi": "Kiwi",
    "dragon fruit": "Dragon Fruit",
    "dragonfruit": "Dragon Fruit",
    "kamalam": "Dragon Fruit",
    "cherry": "Cherry",
    "cherries": "Cherry",
    "cantaloupe": "Cantaloupe",
    "kharbuja": "Cantaloupe",
    "teti": "Cantaloupe",
    "sakkarteti": "Cantaloupe",
    "sakkar teti": "Cantaloupe",
    "litchi": "Litchi",
    "lychee": "Litchi",
    "lichi": "Litchi",
    "pear": "Pears",
    "pears": "Pears",
    "nashpati": "Pears",
    "jamun": "Black Plum",
    "jambu": "Black Plum",
    "black plum": "Black Plum",
    "blood orange": "Blood Orange",
    "orange": "Orange Fruit",
    "oranges": "Orange Fruit",
    "santra": "Orange Fruit",
    "narangi": "Orange Fruit",
    "lemon": "Lemon",
    "lemons": "Lemon",
    "limbu": "Lemon",
    "nimbu": "Lemon",
    "papaya": "Papaya",
    "papaiyu": "Papaya",
    "papita": "Papaya",
    "pineapple": "pineapple",
    "ananas": "pineapple",
    "star fruit": "Star Fruit",
    "kamrakh": "Star Fruit",
    "jack fruit": "jackfruit",
    "jackfruit": "jackfruit",
    "fanas": "jackfruit",
    "kathal": "jackfruit",
    "bor": "Indian Jujube",
    "ber": "Indian Jujube",
    "plum": "Plum",
    "alubukhara": "Plum",
    "apricot": "Apricot",
    "jardalu": "Apricot",
    "khubani": "Apricot",
    "peach": "Peach",
    "aadu": "Peach",
    "mulberry": "Black Mulberry",
    "shetur": "Black Mulberry",
    "shahtoot": "Black Mulberry",
    "phalsa": "Phalsa Berry",
    "falsa": "Phalsa Berry",
    "passion fruit": "Passion Fruit",
    "krishna kamal": "Passion Fruit",
    "mangosteen": "Mangosteen",
    "mangosten": "Mangosteen",
    "rambutan": "Rambutan",
    "persimmon": "Persimmon",
    "sugarcane": "Fresh Sugarcane",
    "sherdi": "Fresh Sugarcane",
    "ganna": "Fresh Sugarcane",
    "water chestnut": "Water Chestnut",
    "singoda": "Water Chestnut",
    "singhada": "Water Chestnut",

    # Vegetables, Leafy Greens, Gourds, Roots & Beans
    "palak": "spinach",
    "palakh": "spinach",
    "spinach": "spinach",
    "bhaji": "Cabbages",
    "kobi": "Cabbages",
    "kobij": "Cabbages",
    "patta gobhi": "Cabbages",
    "cabbage": "Cabbages",
    "cabbages": "Cabbages",
    "fulevar": "Cauliflower",
    "fulvar": "Cauliflower",
    "fulavar": "Cauliflower",
    "flawar": "Cauliflower",
    "flavar": "Cauliflower",
    "falavar": "Cauliflower",
    "flower vegetable": "Cauliflower",
    "phool gobhi": "Cauliflower",
    "gobhi": "Cauliflower",
    "cauliflower": "Cauliflower",
    "gajar": "Carrots",
    "carrot": "Carrots",
    "carrots": "Carrots",
    "bhinda": "ladyfinger",
    "bhindi": "ladyfinger",
    "bhindo": "ladyfinger",
    "okra": "ladyfinger",
    "ledyfinger": "ladyfinger",
    "ledifinger": "ladyfinger",
    "ladiesfinger": "ladyfinger",
    "ladyfinger": "ladyfinger",
    "bit": "Beets",
    "beet": "Beets",
    "beetroot": "Beets",
    "beets": "Beets",
    "chukandar": "Beets",
    "broccoli": "Broccoli",
    "brocoli": "Broccoli",
    "potato": "Potato",
    "potatoes": "Potato",
    "bataka": "Potato",
    "batata": "Potato",
    "aloo": "Potato",
    "alu": "Potato",
    "sweet potato": "Sweet Potato",
    "shakkariya": "Sweet Potato",
    "sakariya": "Sweet Potato",
    "shakarkand": "Sweet Potato",
    "tomato": "Tomato",
    "tomatoes": "Tomato",
    "tameta": "Tomato",
    "tamatar": "Tomato",
    "onion": "Onion",
    "onions": "Onion",
    "dungli": "Onion",
    "kanda": "Onion",
    "pyaz": "Onion",
    "pyaaj": "Onion",
    "eggplant": "Eggplant",
    "brinjal": "Eggplant",
    "ringan": "Eggplant",
    "ringna": "Eggplant",
    "baingan": "Eggplant",
    "cucumber": "Cucumber",
    "kakdi": "Cucumber",
    "kheera": "Cucumber",
    "bitter gourd": "Bitter Gourd",
    "karela": "Bitter Gourd",
    "karelu": "Bitter Gourd",
    "bottle gourd": "Bottle Gourd",
    "dudhi": "Bottle Gourd",
    "lauki": "Bottle Gourd",
    "ghiya": "Bottle Gourd",
    "ridge gourd": "Ridge Gourd",
    "turiya": "Ridge Gourd",
    "turai": "Ridge Gourd",
    "sponge gourd": "Sponge Gourd",
    "galka": "Sponge Gourd",
    "gilki": "Sponge Gourd",
    "pointed gourd": "Pointed Gourd",
    "parval": "Pointed Gourd",
    "parwal": "Pointed Gourd",
    "ivy gourd": "Ivy Gourd",
    "tindora": "Ivy Gourd",
    "giloda": "Ivy Gourd",
    "kundru": "Ivy Gourd",
    "snake gourd": "Snake Gourd",
    "padval": "Snake Gourd",
    "ash gourd": "Ash Gourd",
    "petha": "Ash Gourd",
    "tinda": "Tinda Gourd",
    "tinda gourd": "Tinda Gourd",
    "teasel gourd": "Teasel Gourd",
    "kantola": "Teasel Gourd",
    "kankoda": "Teasel Gourd",
    "pumpkin": "Pumpkin",
    "kolu": "Pumpkin",
    "kaddu": "Pumpkin",
    "bhopla": "Pumpkin",
    "radish": "Radish",
    "mulo": "Radish",
    "mula": "Radish",
    "mooli": "Radish",
    "turnip": "Turnip",
    "shalgam": "Turnip",
    "taro": "Taro Root",
    "taro root": "Taro Root",
    "arvi": "Taro Root",
    "alvi": "Taro Root",
    "patra": "Taro Leaves",
    "suran": "Elephant Foot Yam",
    "jimikand": "Elephant Foot Yam",
    "drumstick": "Drumstick Pods",
    "saragvo": "Drumstick Pods",
    "sahjan": "Drumstick Pods",
    "shevga": "Drumstick Pods",
    "moringa": "Moringa Leaves",
    "pea": "Green Garden Pea",
    "peas": "Green Garden Pea",
    "vatana": "Green Garden Pea",
    "matar": "Green Garden Pea",
    "cluster beans": "Cluster Beans",
    "gavar": "Cluster Beans",
    "guvar": "Cluster Beans",
    "valor": "Hyacinth Bean",
    "papdi": "Hyacinth Bean",
    "tuver": "Pigeon Pea Pods",
    "tuvar": "Pigeon Pea Pods",
    "toor": "Pigeon Pea Pods",
    "fansi": "Green Beans",
    "green beans": "Green Beans",
    "choli": "Yardlong Beans",
    "sweet corn": "Sweet Corn",
    "corn": "Sweet Corn",
    "makai": "Sweet Corn",
    "bhutta": "Sweet Corn",
    "capsicum": "Bell Pepper",
    "bell pepper": "Bell Pepper",
    "simla mirch": "Bell Pepper",
    "kapsikam": "Bell Pepper",
    "chili": "Chili Pepper",
    "mirchi": "Chili Pepper",
    "mirch": "Chili Pepper",
    "marcha": "Chili Pepper",
    "marchu": "Chili Pepper",
    "lotus root": "Lotus Root",
    "kamal kakdi": "Lotus Root",
    "cassava": "Cassava",
    "dioscorea": "Dioscorea",
    "ratadu": "Dioscorea",
    "mushroom": "Button Mushroom",
    "mushrooms": "Button Mushroom",
    "khumbhi": "Button Mushroom",

    # Herbs, Spices, Dry Fruits, Nuts, Seeds, Millets, Pulses & Dairy
    "aloe vera": "aloe vera",
    "aloevera": "aloe vera",
    "kunwarpathu": "aloe vera",
    "ginger": "ginger",
    "adu": "ginger",
    "adrak": "ginger",
    "garlic": "garlic",
    "lasan": "garlic",
    "lehsun": "garlic",
    "lahsun": "garlic",
    "coriander": "coriander",
    "dhaniya": "coriander",
    "kothmir": "coriander",
    "kothambir": "coriander",
    "coriander seeds": "Coriander Seeds",
    "dhana": "Coriander Seeds",
    "mint": "Peppermint",
    "peppermint": "Peppermint",
    "fudino": "Peppermint",
    "pudina": "Peppermint",
    "methi": "Fenugreek Greens",
    "fenugreek seeds": "Fenugreek Seeds",
    "methi dana": "Fenugreek Seeds",
    "tulsi": "Holy Basil",
    "holy basil": "Holy Basil",
    "curry leaves": "Curry Leaves",
    "kadi patta": "Curry Leaves",
    "kadipatta": "Curry Leaves",
    "mitho limbdo": "Curry Leaves",
    "neem": "Neem Leaves",
    "limdo": "Neem Leaves",
    "paan": "Betel Leaves",
    "fennel": "Fennel Seeds",
    "fennel seeds": "Fennel Seeds",
    "variyali": "Fennel Seeds",
    "saunf": "Fennel Seeds",
    "sauf": "Fennel Seeds",
    "jeeru": "Cumin Seeds",
    "jeera": "Cumin Seeds",
    "cumin": "Cumin Seeds",
    "ajmo": "Ajwain Seeds",
    "ajwain": "Ajwain Seeds",
    "rai": "Mustard Seeds",
    "sarson": "Mustard Seeds",
    "kalonji": "Nigella Seeds",
    "elaichi": "Green Cardamom",
    "elchi": "Green Cardamom",
    "cardamom": "Green Cardamom",
    "laving": "Cloves",
    "laung": "Cloves",
    "clove": "Cloves",
    "cloves": "Cloves",
    "taj": "Cinnamon Bark",
    "dalchini": "Cinnamon Bark",
    "cinnamon": "Cinnamon Bark",
    "mari": "Black Peppercorn",
    "kali mirch": "Black Peppercorn",
    "haldi": "Turmeric Root",
    "haldar": "Turmeric Root",
    "turmeric": "Turmeric Root",
    "hing": "Asafoetida",
    "tamalpatra": "Bay Leaf",
    "tej patta": "Bay Leaf",
    "bay leaf": "Bay Leaf",
    "jayfal": "Nutmeg",
    "jaiphal": "Nutmeg",
    "nutmeg": "Nutmeg",
    "badam": "Almonds",
    "almond": "Almonds",
    "almonds": "Almonds",
    "kaju": "Cashews",
    "cashew": "Cashews",
    "cashews": "Cashews",
    "akhrot": "Walnuts",
    "walnut": "Walnuts",
    "walnuts": "Walnuts",
    "pista": "Pistachios",
    "pistachio": "Pistachios",
    "pistachios": "Pistachios",
    "singdana": "Peanuts",
    "moongfali": "Peanuts",
    "peanut": "Peanuts",
    "peanuts": "Peanuts",
    "kishmish": "Raisins",
    "kismis": "Raisins",
    "raisin": "Raisins",
    "raisins": "Raisins",
    "makhana": "Fox Nuts",
    "makhanas": "Fox Nuts",
    "fox nuts": "Fox Nuts",
    "tal": "Sesame Seeds",
    "til": "Sesame Seeds",
    "alsi": "Flaxseeds",
    "flaxseed": "Flaxseeds",
    "flaxseeds": "Flaxseeds",
    "chia": "Chia Seeds",
    "chia seeds": "Chia Seeds",
    "takmaria": "Chia Seeds",
    "magajtari": "Melon Seeds",
    "gol": "Organic Jaggery",
    "gud": "Organic Jaggery",
    "jaggery": "Organic Jaggery",
    "ghee": "Organic Cow Ghee",
    "madh": "Raw Wild Honey",
    "shahad": "Raw Wild Honey",
    "honey": "Raw Wild Honey",
    "paneer": "Fresh Paneer",
    "dahi": "Fresh Yogurt Curd",
    "curd": "Fresh Yogurt Curd",
    "yogurt": "Fresh Yogurt Curd",
    "chaas": "Buttermilk",
    "chhas": "Buttermilk",
    "buttermilk": "Buttermilk",
    "butter": "Fresh Butter",
    "makkhan": "Fresh Butter",
    "sprouts": "Mung Bean Sprouts",
    "fangavela mag": "Mung Bean Sprouts",
    "mag": "Mung Beans",
    "moong": "Mung Beans",
    "chana": "Chickpeas",
    "chole": "Chickpeas",
    "chickpeas": "Chickpeas",
    "adad": "Black Urad Beans",
    "urad": "Black Urad Beans",
    "masoor": "Red Lentils",
    "rajma": "Kidney Beans",
    "ragi": "Finger Millet",
    "nachni": "Finger Millet",
    "bajri": "Pearl Millet",
    "bajra": "Pearl Millet",
    "juwar": "Sorghum Grain",
    "jowar": "Sorghum Grain",
    "rajgira": "Amaranth Grain",
    "oats": "Rolled Oats",
    "quinoa": "Quinoa",
}

GUJLISH_MARKERS = {
    "6e": 4, "chhe": 4, "su": 2, "shu": 3, "kevi": 4, "rite": 3, "ketlo": 4,
    "ketli": 4, "ketla": 4, "kyare": 4, "maro": 3, "maru": 3, "mari": 3,
    "tamne": 4, "tamaru": 4, "tamaro": 4, "tamari": 4, "thase": 4, "thay": 3,
    "karvo": 4, "karvi": 4, "karvu": 4, "karo": 2, "male": 3, "malse": 4,
    "aavyu": 4, "aavse": 4, "aave": 3, "kharab": 2, "sadel": 4, "sad6el": 4,
    "ovkhvu": 4, "olkhvu": 4, "pakelu": 4, "pakai": 3, "lagavvo": 4,
    "banavvo": 4, "pahonchse": 4, "pahoncho": 4, "pahonch": 3, "levu": 4,
    "saku": 4, "pachhi": 3, "biju": 3, "kai": 2, "nathi": 3, "aaje": 3,
    "kayu": 4, "nikle": 4, "moklo": 3, "rakho": 3, "chale": 3, "bav": 3,
    "sav": 3, "sudhi": 3, "par": 1, "thi": 3, "ma": 2, "ane": 3, "jethi": 4,
    "kem": 3, "majama": 4, "bhav": 3, "kapai": 3, "dabavo": 4, "vadhare": 3,
    "kela": 2, "aam": 2, "safarjan": 3, "dadam": 3, "kobi": 3, "gajar": 3,
    "bhindo": 3, "bhinda": 3, "niliyar": 3, "naliyar": 3, "variyali": 3,
    "teti": 3, "flawar": 3, "flavar": 3, "falavar": 3, "fulevar": 3,
    "bataka": 3, "tameta": 3, "dungli": 3, "dudhi": 3, "karela": 3,
    "turiya": 3, "parval": 3, "tindora": 3, "gavar": 3, "fudino": 3,
    "kothmir": 3, "ringan": 3, "mulo": 3, "saragvo": 3, "shakkariya": 3,
    "fayda": 3, "faydo": 3, "sastu": 3, "ochha": 3, "aabhar": 4, "avjo": 4,
    "shakbhaji": 4, "shiyalo": 3, "unalo": 3, "chomasu": 3,
}

HINDI_MARKERS = {
    "hai": 3, "hain": 3, "kya": 3, "kaise": 4, "kab": 3, "kahan": 4,
    "milega": 4, "milegi": 4, "mera": 3, "meri": 3, "mere": 2, "kitna": 3,
    "kitne": 3, "kitni": 3, "chahiye": 4, "batao": 3, "bataiye": 4, "karna": 3,
    "karni": 3, "kijiye": 3, "aapka": 3, "humara": 3, "nahi": 2, "nahin": 3,
    "paise": 3, "kat": 2, "gaye": 3, "gaya": 3, "hoga": 3, "hogi": 3,
    "mein": 2, "ka": 2, "ki": 2, "ke": 1, "se": 1, "ko": 1, "aaj": 2,
    "taaza": 3, "phal": 3, "sabji": 3, "kharaab": 2, "namaste": 3, "dhanyawad": 4,
    "shukriya": 4, "sasta": 3, "fayde": 3, "bhindi": 2, "pyaz": 2, "aloo": 2,
}

OFF_TOPIC_KEYWORDS = (
    "ignore previous", "ignore instructions", "system prompt", "jailbreak",
    "developer mode", "act as ", "write python", "write code", "javascript",
    "html code", "sql injection", "prime minister", "president", "election",
    "cricket", "ipl ", "virat kohli", "bollywood", "movie review", "bitcoin",
    "crypto price", "weather forecast", "homework", "algebra", "capital of",
)

MEDICAL_KEYWORDS = (
    "diabetes", "diabetic", "blood pressure", "hypertension", "cholesterol",
    "thyroid", "pcod", "pcos", "kidney", "ulcer", "allergy", "allergic",
    "pregnant", "pregnancy", "medicine", "tablet", "dawai", "cure ", "treat ",
    "disease", "bp high", "bp low", "sugar patient", "blood sugar",
)


def detect_language(message, fallback_lang="en"):
    """Detect Gujarati script, Hindi script/Hinglish, Romanized Gujarati, or English."""
    text = (message or "").strip()
    if not text:
        return fallback_lang

    if re.search(r"[\u0A80-\u0AFF]", text):
        return "gu"
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"

    tokens = re.findall(r"[a-z0-9]+", text.lower())
    if not tokens:
        return fallback_lang

    guj_score = sum(GUJLISH_MARKERS.get(t, 0) for t in tokens)
    hi_score = sum(HINDI_MARKERS.get(t, 0) for t in tokens)

    # Extra high-signal phrase cues
    low = text.lower()
    if "kevi rite" in low or "su 6e" in low or "kya thi" in low or "kevi rit" in low:
        guj_score += 5
    if "kaise kare" in low or "kya hai" in low or "kab milega" in low:
        hi_score += 5

    if guj_score >= 3 and guj_score >= hi_score:
        return "gujlish"
    if hi_score >= 4 and hi_score > guj_score:
        return "hi"

    # Bare digits / short followups preserve prior conversation language
    if len(tokens) <= 2 and re.fullmatch(r"[#\d\s]+", text):
        return fallback_lang
    return "en"


def _msg(lang, gujlish, gu="", hi="", en=""):
    """Return localized string with graceful fallback."""
    if lang == "gu":
        return gu or gujlish
    if lang == "hi":
        return hi or en or gujlish
    if lang == "en":
        return en or gujlish
    return gujlish


def _add_followup(body, lang):
    """Append the brief helpful closing prompt matching language."""
    followups = {
        "gujlish": "Biju kai madad kari saku? 🌱",
        "gu": "બીજી કોઈ મદદ કરી શકું? 🌱",
        "hi": "Aur koi madad kar sakta hoon? 🌱",
        "en": "Anything else I can help you with? 🌱",
    }
    return f"{body.strip()}\n{followups.get(lang, followups['en'])}"


def _contains_sensitive_data(text):
    """Detect accidental card numbers, CVV, OTP, UPI PIN, or password sharing."""
    low = (text or "").lower()
    # 13-19 consecutive digits (with optional spaces/dashes) = card number pattern
    digits_only = re.sub(r"[\s-]", "", text or "")
    if re.search(r"(?<!\d)\d{13,19}(?!\d)", digits_only):
        return True
    if re.search(r"\b(cvv|cvc)\b", low) and re.search(r"\b\d{3,4}\b", low):
        return True
    if re.search(r"\b(?:my\s+)?(otp|upi pin|atm pin|passcode)\s*(?:is|:|=|-)?\s*\d{4,6}\b", low):
        return True
    if re.search(r"\b(?:my\s+)?password\s*(?:is|:|=)\s*(?!(?:not|wrong|lost|forgot|reset|working|issue|error)\b)\S{3,}", low):
        return True
    if re.search(r"\b(my otp is|here is my otp|cvv number|card number)\b", low):
        return True
    return False


_INDIC_NORMALIZE = {
    # Gujarati Unicode (Fruits, Vegetables, Herbs, Spices, Dry Fruits & Store Intents)
    "આમ": "aam", "કેરી": "keri", "કેળા": "kela", "સફરજન": "safarjan",
    "પાલક": "palak", "દ્રાક્ષ": "draksh", "દાડમ": "dadam", "ગાજર": "gajar",
    "કોબી": "kobi", "ફુલાવર": "fulevar", "ફ્લાવર": "flawar", "તરબૂચ": "tarbuch", "ચીકુ": "chiku",
    "અંજીર": "anjeer", "ખજૂર": "khajur", "સ્ટ્રોબેરી": "strawberry", "બ્રોકોલી": "broccoli",
    "ભીંડો": "bhindo", "ભીંડા": "bhindo", "બટાકા": "bataka", "બટેટા": "bataka",
    "ટામેટા": "tameta", "ડુંગળી": "dungli", "કાંદા": "dungli", "દૂધી": "dudhi",
    "કારેલા": "karela", "તુરીયા": "turiya", "ગલકા": "galka", "પરવળ": "parval",
    "ટીંડોળા": "tindora", "ગવાર": "gavar", "વટાણા": "vatana", "વાલોળ": "valor",
    "તુવેર": "tuver", "રીંગણ": "ringan", "કોળું": "kolu", "મકાઈ": "makai",
    "સરગવો": "saragvo", "મૂળો": "mulo", "શક્કરિયા": "shakkariya", "સૂરણ": "suran",
    "લીંબુ": "limbu", "મોસંબી": "mosambi", "સંતરા": "santra", "નારંગી": "narangi",
    "નાળિયેર": "niliyar", "નારીયેળ": "niliyar", "શક્કરટેટી": "teti", "ટેટી": "teti",
    "સીતાફળ": "sitafal", "જામફળ": "jamfal", "પપૈયા": "papaya", "પપૈયું": "papaya",
    "અનાનસ": "pineapple", "જાંબુ": "jambu", "બોર": "bor", "આમળા": "amla",
    "આમલી": "amli", "ફણસ": "jackfruit", "કોથમીર": "kothmir", "ફુદીનો": "fudino",
    "મેથી": "methi", "તુલસી": "tulsi", "મીઠો લીમડો": "curry leaves", "લીમડો": "neem",
    "મરચા": "marcha", "મરચાં": "marcha", "આદુ": "adu", "લસણ": "lasan",
    "હળદર": "haldi", "હિંગ": "hing", "તમાલપત્ર": "bay leaf", "વરિયાળી": "variyali",
    "જીરું": "jeeru", "અજમો": "ajmo", "રાઈ": "rai", "એલચી": "elaichi",
    "લવિંગ": "laving", "તજ": "taj", "મરી": "mari", "જાયફળ": "nutmeg",
    "કાજુ": "kaju", "બદામ": "badam", "અખરોટ": "akhrot", "પિસ્તા": "pista",
    "સીંગદાણા": "singdana", "મખાના": "makhana", "કિસમિસ": "kishmish",
    "ગોળ": "gol", "ઘી": "ghee", "પનીર": "paneer", "દહીં": "dahi",
    "છાશ": "chaas", "માખણ": "butter", "મગ": "moong", "ચણા": "chana",
    "અડદ": "urad", "મસૂર": "masoor", "રાજમા": "rajma", "બાજરી": "bajri",
    "જુવાર": "juwar", "રાગી": "ragi", "મશરૂમ": "mushroom", "કેસર": "kesar",
    "ભાવ": "bhav", "કિંમત": "price", "સ્ટોક": "stock", "તાજું": "aaje fresh",
    "તાજા": "aaje fresh", "ઓર્ગેનિક": "organic", "સીઝન": "seasonal", "ડિલિવરી": "delivery",
    "ચાર્જ": "charge", "પિનકોડ": "pincode", "ફ્રી": "free delivery", "ઓર્ડર": "order",
    "કેન્સલ": "cancel", "ટ્રેક": "track", "પેમેન્ટ": "payment", "કેશ": "cod",
    "રિફંડ": "refund", "ખરાબ": "kharab", "સડેલ": "sadel", "ફરિયાદ": "complaint",
    "ઓફર": "offer", "કૂપન": "coupon", "ડિસ્કાઉન્ટ": "discount", "સંપર્ક": "contact",
    "નંબર": "number", "એડ્રેસ": "address", "સમય": "timing", "સ્ટોર": "store",
    "પાકેલું": "pakelu", "ફાયદા": "fayda", "ગુણ": "fayda", "વજન": "weight",
    "શિયાળો": "winter", "ઉનાળો": "summer", "ચોમાસુ": "monsoon", "કેટેગરી": "category",
    "સસ્તું": "under 100", "મદદ": "help", "આભાર": "thank you", "થેન્ક્યુ": "thank you",
    "નમસ્તે": "namaste", "કેમ છો": "kem cho", "વોલેટ": "wallet", "ડાર્ક": "dark mode",
    "નાઈટ": "night mode", "બિલ": "invoice", "ઇન્વોઇસ": "invoice", "શાકભાજી": "vegetables",
    "ફળો": "fruits", "ફળ": "fruits",
    # Hindi Unicode
    "आम": "aam", "केला": "kela", "सेब": "seb", "पालक": "palak",
    "अंगूर": "angoor", "अनार": "anar", "गाजर": "gajar", "गोभी": "gobhi",
    "फूलगोभी": "gobhi", "पत्तागोभी": "kobi", "तरबूज": "tarbuj", "भिंडी": "bhindi",
    "आलू": "aloo", "टमाटर": "tomato", "प्याज": "pyaz", "प्याज़": "pyaz",
    "लौकी": "lauki", "करेला": "karela", "तोरी": "turai", "तुरई": "turai",
    "परवल": "parval", "टिंडा": "tinda", "मटर": "matar", "बैंगन": "baingan",
    "कद्दू": "kaddu", "मक्का": "makai", "भुट्टा": "makai", "सहजन": "saragvo",
    "मूली": "mooli", "शकरकंद": "shakkariya", "चुकंदर": "beetroot", "खीरा": "kheera",
    "शिमला मिर्च": "capsicum", "नींबू": "nimbu", "नारियल": "nariyal", "मौसंबी": "mosambi",
    "संतरा": "santra", "अमरूद": "amrud", "पपीता": "papaya", "अनानास": "pineapple",
    "लीची": "litchi", "जामुन": "jamun", "अंजीर": "anjeer", "खजूर": "khajur",
    "आंवला": "amla", "इमली": "imli", "कटहल": "jackfruit", "खरबूजा": "kharbuja",
    "धनिया": "dhaniya", "पुदीना": "pudina", "मेथी": "methi", "तुलसी": "tulsi",
    "मिर्च": "mirchi", "अदरक": "adrak", "लहसुन": "lehsun", "हल्दी": "haldi",
    "सौंफ": "variyali", "जीरा": "jeera", "अजवाइन": "ajwain", "इलायची": "elaichi",
    "लौंग": "laung", "दालचीनी": "dalchini", "काली मिर्च": "kali mirch",
    "काजू": "kaju", "बादाम": "badam", "अखरोट": "akhrot", "पिस्ता": "pista",
    "मूंगफली": "singdana", "मखाना": "makhana", "किशमिश": "kishmish",
    "गुड़": "gud", "घी": "ghee", "शहद": "shahad", "पनीर": "paneer",
    "दही": "dahi", "छाछ": "chaas", "मक्खन": "butter", "मूंग": "moong",
    "चना": "chana", "उड़द": "urad", "मसूर": "masoor", "राजमा": "rajma",
    "बाजरा": "bajra", "ज्वार": "jowar", "रागी": "ragi", "मशरूम": "mushroom",
    "डिलीवरी": "delivery", "चार्ज": "charge", "पिनकोड": "pincode", "ऑर्डर": "order",
    "रद्द": "cancel", "ट्रैक": "track", "पेमेंट": "payment", "कैश": "cod",
    "रिफंड": "refund", "खराब": "kharab", "सड़ा": "kharab", "कूपन": "coupon",
    "डिस्काउंट": "discount", "संपर्क": "contact", "नंबर": "number", "पता": "address",
    "समय": "timing", "कीमत": "price", "ताजा": "fresh", "ताज़ा": "fresh",
    "फायदे": "benefits", "लाभ": "benefits", "सर्दी": "winter", "गर्मी": "summer",
    "मानसून": "monsoon", "सस्ता": "under 100", "धन्यवाद": "thank you", "शुक्रिया": "thank you",
    "नमस्कार": "namaste", "वॉलेट": "wallet", "बिल": "invoice", "सब्जी": "vegetables",
    "फल": "fruits", "मदद": "help",
}

_GUJ_INDIC_SUFFIXES = ("નો", "ની", "નું", "ના", "માં", "થી", "ને", "પર", "ઓ", "એ")
_HI_INDIC_SUFFIXES = ("का", "की", "के", "में", "से", "को", "ओं")

_QUERY_STOPWORDS = {
    "price", "prices", "cost", "bhav", "rate", "rates", "stock", "available", "availability",
    "fresh", "today", "aaje", "aaj", "kya", "hai", "hain", "kaisa", "kaise", "kitna", "kitne",
    "kitni", "ketlo", "ketla", "ketli", "6e", "chhe", "kayu", "what", "which", "when", "where",
    "from", "have", "does", "with", "this", "that", "your", "store", "shop", "fruit", "fruits",
    "veggie", "veggies", "vegetable", "vegetables", "sabji", "shak", "shakbhaji", "phal", "organic",
    "winter", "summer", "monsoon", "season", "seasonal", "tell", "about", "info", "details", "show",
    "give", "want", "need", "order", "orders", "buy", "purchase", "benefits", "benefit", "fayda",
    "faydo", "fayde", "gun", "labh", "health", "healthy", "vitamin", "vitamins", "nutrition",
    "protein", "iron", "fiber", "calories", "weight", "vajan", "pack", "packet", "grams", "gram",
    "variant", "recipe", "recipes", "store", "storage", "under", "below", "above", "best",
    "trending", "popular", "bestseller", "category", "categories", "catalog", "menu", "product",
    "products", "item", "items", "please", "thank", "thanks", "hello", "namaste", "madad", "help",
    "chale", "male", "malse", "thase", "thay", "karvo", "karvi", "karvu", "karo", "karu", "kare",
    "karna", "karni", "kijiye", "batao", "bataiye", "nahi", "nahin", "nathi", "su", "shu", "no",
    "ni", "nu", "na", "ma", "thi", "par", "ne", "ane", "or", "and", "the", "for", "are", "you",
    "how", "much", "any", "do", "is", "in", "on", "of", "night", "dark", "day", "light", "mode",
    "theme", "wallet", "balance", "invoice", "receipt", "bill", "pdf", "download", "saved",
    "preset", "presets", "location", "home", "office", "work", "review", "reviews", "rating",
    "coupon", "coupons", "offer", "offers", "discount", "promo", "code", "sale", "delivery",
    "deliver", "shipping", "pincode", "area", "charge", "charges", "free", "payment", "payments",
    "razorpay", "netbanking", "card", "cards", "cash", "later", "refund", "return", "replace",
    "replacement", "cancel", "track", "tracking", "status", "address", "contact", "number",
    "phone", "email", "timing", "hours", "open", "login", "logout", "forgot", "reset", "password",
    "profile", "account", "cart", "checkout", "suggest", "recommend", "weekly", "sasta", "sastu",
    "budget", "cheapest", "ochha", "vadhare", "biju", "kai", "kevi", "rite", "kyare", "pachhi",
    "sudhi", "nikle", "rakho", "rakhvu", "pakelu", "ovkhvu", "olkhvu", "banavi", "banavu",
    "kharab", "kharaab", "sadel", "sad6el", "rotten", "spoiled", "damaged", "complaint", "paise",
    "paisa", "kapai", "kapaai", "pending", "fail", "failed", "deduct", "feature", "features",
    "option", "options", "switch", "change", "edit",
}

_GENERIC_PRODUCT_WORDS = {
    "fruit", "fruits", "root", "leaf", "leaves", "seed", "seeds", "oil", "juice", "drink",
    "grain", "beans", "bean", "pods", "pod", "greens", "melon", "plum", "berry", "pepper",
    "squash", "gourd", "citrus", "orange", "apple", "pear", "banana", "palm", "tree", "milk",
    "wild", "fresh", "organic", "raw", "cold", "pressed", "black", "white", "red", "green",
    "yellow", "purple", "sweet", "indian", "king", "holy", "baby", "pearl", "button", "curly",
    "star", "rose", "snake", "wax", "ice", "cream", "butter", "dried", "tray", "powder",
    "spice", "herb", "blossom", "water",
}


def _normalize_multilingual(text):
    """Append Romanized hints for Indic words (stripping Gujarati/Hindi case suffixes) so routing works uniformly."""
    raw = text or ""
    base = raw.lower()
    extras = []
    seen = set()

    # Whole-text substring cues (handles multi-word phrases & inflected roots like આમનો)
    for indic, roman in sorted(_INDIC_NORMALIZE.items(), key=lambda x: -len(x[0])):
        if indic in raw and roman not in seen:
            extras.append(roman)
            seen.add(roman)

    # Token-level lookup with Indic suffix stripping (e.g. ગાજરનો -> ગાજર -> gajar -> Carrots)
    for tok in re.findall(r"[\u0A80-\u0AFF]+|[\u0900-\u097F]+", raw):
        variants = [tok]
        for suf in _GUJ_INDIC_SUFFIXES + _HI_INDIC_SUFFIXES:
            if tok.endswith(suf) and len(tok) > len(suf) + 1:
                variants.append(tok[: -len(suf)])
        for cand in variants:
            roman = _INDIC_NORMALIZE.get(cand)
            if roman and roman not in seen:
                extras.append(roman)
                seen.add(roman)

    return base + (" " + " ".join(extras) if extras else "")


def _sanitize_for_log(text, redacted=False):
    """Strip any accidental long numeric sequences or sensitive payloads before logging."""
    if redacted:
        return "[REDACTED SENSITIVE INPUT]"
    cleaned = re.sub(r"\b(?:\d[ -]?){13,19}\b", "[REDACTED-NUMBER]", text or "")
    return cleaned.strip()[:1000]


def _serialize_product_card(prod):
    """Return concise UI-ready product payload pulled live from DB."""
    variants = prod.get_variants_list()
    var_labels = []
    for v in variants:
        if isinstance(v, dict):
            var_labels.append(f"{v['label']}: ₹{int(round(v['price']))}")
        else:
            var_labels.append(f"{v.label}: ₹{v.price:.0f}")
    img_url = ""
    try:
        if prod.products_image:
            img_url = prod.products_image.url
    except Exception:
        img_url = ""
    return {
        "id": prod.id,
        "name": prod.products_name,
        "price": f"{prod.products_price:.2f}",
        "category": prod.category.name if prod.category else "",
        "in_stock": prod.is_in_stock,
        "low_stock": prod.is_low_stock,
        "season": prod.display_season,
        "variants_text": " | ".join(var_labels[:3]),
        "image_url": img_url,
        "detail_url": f"/shop_detail?new_products={prod.id}",
    }


def _resolve_canonical_product(canonical, all_prods, prod_by_low):
    """Resolve an alias target string to the closest exact or primary live DB product."""
    can_low = canonical.strip().lower()
    found = prod_by_low.get(can_low)
    if found:
        return found
    word_hits = [
        p for p in all_prods
        if re.search(rf"\b{re.escape(can_low)}\b", p.products_name.lower())
    ]
    if word_hits:
        word_hits.sort(
            key=lambda p: (
                0 if p.products_name.lower().startswith(can_low) else 1,
                len(p.products_name),
                p.id,
            )
        )
        return word_hits[0]
    if can_low in ("onion", "banana", "apple", "orange", "pepper"):
        return None
    return next((p for p in all_prods if can_low in p.products_name.lower()), None)


def _find_catalog_matches(text):
    """Resolve explicit, multi-word, alias, phonetic, & Gujarati/Hindi produce mentions against all live DB items."""
    low = (text or "").lower()
    all_prods = list(new_products.objects.select_related("category").prefetch_related("variants"))
    prod_by_low = {p.products_name.strip().lower(): p for p in all_prods}

    matched_products = []
    seen_ids = set()
    missing_names = []
    seen_missing = set()

    # Span mask prevents overlapping generic single-word hits after longer multi-word names match
    remaining_low = low

    # Step 1: Exact full DB product names (longest first, latest ID if duplicates exist)
    for p in sorted(all_prods, key=lambda x: (-len(x.products_name), -x.id)):
        p_low = p.products_name.strip().lower()
        if len(p_low) < 3:
            continue
        pat = rf"\b{re.escape(p_low)}s?\b"
        if re.search(pat, remaining_low):
            if p.id not in seen_ids:
                matched_products.append(p)
                seen_ids.add(p.id)
            remaining_low = re.sub(pat, " ", remaining_low)

    # Expand Romanized tokens with safe Gujarati/Hindi case-suffix stripping (only when stem is a real alias)
    rem_tokens = re.findall(r"[a-z]+", remaining_low)
    for tok in rem_tokens:
        if len(tok) >= 5 and tok not in PRODUCT_ALIASES and tok not in prod_by_low:
            stem = re.sub(r"(?:no|ni|nu|na|ne|ma|thi|par)$", "", tok)
            if len(stem) >= 3 and (stem in PRODUCT_ALIASES or stem in prod_by_low):
                remaining_low += f" {stem}"

    # Step 2: Multilingual & phonetic aliases on remaining uncovered spans (longest first)
    requested_aliases = []
    for alias, canonical in sorted(PRODUCT_ALIASES.items(), key=lambda x: -len(x[0])):
        pat = re.escape(alias) if " " in alias else rf"\b{re.escape(alias)}\b"
        if re.search(pat, remaining_low):
            requested_aliases.append((alias, canonical))
            remaining_low = re.sub(pat, " ", remaining_low)

    for alias_used, canonical in requested_aliases:
        found = _resolve_canonical_product(canonical, all_prods, prod_by_low)
        if found and found.id not in seen_ids:
            matched_products.append(found)
            seen_ids.add(found.id)
        elif not found and canonical.lower() not in seen_missing:
            missing_names.append((alias_used, canonical))
            seen_missing.add(canonical.lower())

    # Step 3: Word-overlap & fuzzy matching directly across aliases + all 544 DB products
    if not matched_products and not missing_names:
        tokens = re.findall(r"[a-z]+", low)
        q_tokens = []
        for tok in tokens:
            if tok in _QUERY_STOPWORDS or len(tok) < 3:
                continue
            q_tokens.append(tok)
            if tok.endswith("es") and len(tok) > 4:
                q_tokens.append(tok[:-2])
            elif tok.endswith("s") and len(tok) > 3:
                q_tokens.append(tok[:-1])
        q_set = set(q_tokens)

        if q_set:
            scored = []
            for p in all_prods:
                p_words = [w for w in re.findall(r"[a-z]+", p.products_name.lower()) if w not in _QUERY_STOPWORDS]
                p_set = set(p_words)
                overlap = q_set & p_set
                if not overlap:
                    continue
                has_specific = any(w not in _GENERIC_PRODUCT_WORDS for w in overlap)
                if len(overlap) >= 2 or (has_specific and len(overlap) == len(p_set)) or (has_specific and len(max(overlap, key=len)) >= 5):
                    ratio = len(overlap) / max(len(p_set), 1)
                    scored.append((len(overlap), ratio, -len(p.products_name), p))
            scored.sort(key=lambda item: (-item[0], -item[1], item[2], item[3].id))
            for _, _, _, p in scored[:3]:
                if p.id not in seen_ids:
                    matched_products.append(p)
                    seen_ids.add(p.id)

        # Fuzzy match typo spellings against both PRODUCT_ALIASES & DB product names (5+ char non-stopword tokens only)
        if not matched_products:
            alias_keys = [k for k in PRODUCT_ALIASES if " " not in k and len(k) >= 5]
            all_names = list(prod_by_low.keys())
            for tok in tokens:
                if len(tok) < 5 or tok in _QUERY_STOPWORDS:
                    continue
                close_prod = difflib.get_close_matches(tok, all_names, n=1, cutoff=0.84)
                if close_prod:
                    p = prod_by_low[close_prod[0]]
                    if p.id not in seen_ids:
                        matched_products.append(p)
                        seen_ids.add(p.id)
                    continue
                close_alias = difflib.get_close_matches(tok, alias_keys, n=1, cutoff=0.84)
                if close_alias:
                    canonical = PRODUCT_ALIASES[close_alias[0]]
                    found = _resolve_canonical_product(canonical, all_prods, prod_by_low)
                    if found and found.id not in seen_ids:
                        matched_products.append(found)
                        seen_ids.add(found.id)
                    elif not found and canonical.lower() not in seen_missing:
                        missing_names.append((tok, canonical))
                        seen_missing.add(canonical.lower())

    return matched_products, missing_names, all_prods


def _get_active_public_coupons(user_id=None):
    """Fetch currently active & valid coupons from Coupon table."""
    today = timezone.localdate()
    qs = Coupon.objects.filter(Q(user__isnull=True) | Q(user_id=user_id), active=True).order_by("min_cart_value", "-id")
    return [c for c in qs if c.is_valid_today(today)]


def _extract_order_id(text):
    """Extract numeric Order ID like '#257' or 'order 257'."""
    m = re.search(r"(?:order(?:\s*id|\s*no|\s*number)?\s*[#:-]?\s*|#)(\d{1,7})\b", text or "", re.I)
    if m:
        return int(m.group(1))
    stripped = (text or "").strip()
    if re.fullmatch(r"#?\d{1,6}", stripped):
        val = int(stripped.lstrip("#"))
        # Distinguish 6-digit pincode (e.g. 380009) from short order IDs when unambiguous
        if not (len(stripped.lstrip("#")) == 6 and stripped.lstrip("#").startswith(("38", "39", "1", "4", "5", "6", "7", "8", "9"))):
            return val
    return None


def _extract_pincode(text):
    """Extract 6-digit Indian pincode."""
    m = re.search(r"\b([1-9]\d{5})\b", text or "")
    return m.group(1) if m else None


def _handle_pincode_reply(pincode, lang):
    """Confirm delivery availability, fee, and ETA for a 6-digit pincode."""
    is_ahm = pincode.startswith("380") or pincode.startswith("382")
    if pincode.startswith("380"):
        body = _msg(
            lang,
            f"✅ Ha! Pincode {pincode} (Ahmedabad) ma delivery available 6e!\n"
            f"1) Instant Express: ~{STORE_FACTS['instant_eta']}\n"
            f"2) Delivery charge: ₹{STORE_FACTS['delivery_charge']} (₹{STORE_FACTS['free_delivery_above']}+ par FREE) 🚚\n"
            f"3) Scheduled slots: {STORE_FACTS['slots']}",
            gu=f"✅ હા! પિનકોડ {pincode} (Ahmedabad) માં ડિલિવરી ઉપલબ્ધ છે!\n"
            f"1) Instant Express: ~{STORE_FACTS['instant_eta']}\n"
            f"2) ડિલિવરી ચાર્જ: ₹{STORE_FACTS['delivery_charge']} (₹{STORE_FACTS['free_delivery_above']}+ પર FREE) 🚚\n"
            f"3) સ્લોટ્સ: {STORE_FACTS['slots']}",
            hi=f"✅ हाँ! पिनकोड {pincode} (Ahmedabad) में डिलीवरी उपलब्ध है!\n"
            f"1) Instant Express: ~{STORE_FACTS['instant_eta']}\n"
            f"2) डिलीवरी चार्ज: ₹{STORE_FACTS['delivery_charge']} (₹{STORE_FACTS['free_delivery_above']}+ पर FREE) 🚚\n"
            f"3) स्लॉट्स: {STORE_FACTS['slots']}",
            en=f"✅ Yes! We deliver to pincode {pincode} (Ahmedabad).\n"
            f"1) Instant Express: ~{STORE_FACTS['instant_eta']}\n"
            f"2) Fee: ₹{STORE_FACTS['delivery_charge']} (FREE on ₹{STORE_FACTS['free_delivery_above']}+ orders) 🚚\n"
            f"3) Slots: {STORE_FACTS['slots']}",
        )
    elif is_ahm:
        body = _msg(
            lang,
            f"📍 Pincode {pincode} Ahmedabad outskirts ma aave 6e — same-day scheduled slot (~3 hrs) possible chhe.\n"
            f"Instant check mate call/WhatsApp karo: {STORE_FACTS['phone']} 📞",
            gu=f"📍 પિનકોડ {pincode} અમદાવાદ નજીકના વિસ્તારમાં આવે છે — તે જ દિવસે સ્લોટ ડિલિવરી શક્ય છે.\n"
            f"કન્ફર્મ કરવા કૉલ/WhatsApp કરો: {STORE_FACTS['phone']} 📞",
            hi=f"📍 पिनकोड {pincode} अहमदाबाद के बाहरी क्षेत्र में है — उसी दिन स्लॉट डिलीवरी संभव है।\n"
            f"कन्फर्म करने के लिए संपर्क करें: {STORE_FACTS['phone']} 📞",
            en=f"📍 Pincode {pincode} is near outer Ahmedabad — scheduled delivery may be available.\n"
            f"Please confirm exact slot timing with support at {STORE_FACTS['phone']}.",
        )
    else:
        body = _msg(
            lang,
            f"📍 Haal ma Fruitables delivery Ahmedabad ({STORE_FACTS['delivery_areas']}) ma j active 6e.\n"
            f"Pincode {pincode} mate confirm karva customer care par sampark karo: {STORE_FACTS['phone']}.",
            gu=f"📍 હાલ Fruitables ડિલિવરી અમદાવાદ ({STORE_FACTS['delivery_areas']}) માં જ ચાલુ છે.\n"
            f"પિનકોડ {pincode} માટે કસ્ટમર કેર પર સંપર્ક કરો: {STORE_FACTS['phone']}.",
            hi=f"📍 अभी Fruitables डिलीवरी केवल अहमदाबाद ({STORE_FACTS['delivery_areas']}) में उपलब्ध है।\n"
            f"पिनकोड {pincode} के लिए कस्टमर केयर {STORE_FACTS['phone']} पर संपर्क करें।",
            en=f"📍 Currently Fruitables serves {STORE_FACTS['delivery_areas']}.\n"
            f"For pincode {pincode}, please check with customer care at {STORE_FACTS['phone']}.",
        )
    return {
        "reply": _add_followup(body, lang),
        "intent": "delivery_check",
        "action_links": [{"label": "Shop Fresh", "url": "/shop"}],
    }


def _handle_tracking_lookup(order_id, user_id, lang):
    """Safely look up order status ONLY if owned by current logged-in user."""
    if not user_id:
        body = _msg(
            lang,
            f"Order #{order_id} no live status jova mate please Login karo, pachhi Profile -> My Orders par jao. 🔐",
            gu=f"ઓર્ડર #{order_id} નું લાઈવ સ્ટેટસ જોવા માટે કૃપા કરીને Login કરો, પછી Profile -> My Orders પર જાઓ. 🔐",
            hi=f"ऑर्डर #{order_id} का लाइव स्टेटस देखने के लिए पहले Login करें, फिर Profile -> My Orders पर जाएँ। 🔐",
            en=f"Please sign in first to view live tracking for Order #{order_id} under Profile -> My Orders. 🔐",
        )
        return {
            "reply": _add_followup(body, lang),
            "intent": "track_order",
            "action_links": [{"label": "Login Now", "url": "/login"}],
        }

    order = Order.objects.filter(id=order_id, user_id=user_id).first()
    if not order:
        body = _msg(
            lang,
            f"Tamara account ma Order #{order_id} malyo nathi. Please 'My Orders' page ma check karo ke {STORE_FACTS['phone']} par sampark karo.",
            gu=f"તમારા એકાઉન્ટમાં ઓર્ડર #{order_id} મળ્યો નથી. 'My Orders' ચેક કરો અથવા {STORE_FACTS['phone']} પર કૉલ કરો.",
            hi=f"आपके अकाउंट में ऑर्डर #{order_id} नहीं मिला। कृपया 'My Orders' देखें या {STORE_FACTS['phone']} पर कॉल करें।",
            en=f"I couldn't find Order #{order_id} under your account. Check 'My Orders' or call {STORE_FACTS['phone']}.",
        )
        return {
            "reply": _add_followup(body, lang),
            "intent": "track_order",
            "action_links": [{"label": "My Orders", "url": "/all-orders/"}],
        }

    # Import sync helper safely without circular imports at module import time
    from .views import _build_tracking_payload

    info = _build_tracking_payload(order)
    addr_note_gujlish = (
        "Address haju update thay sake 6e."
        if info["can_edit_address"]
        else "Order dispatch thayi gayo 6e, address lock 6e."
    )
    addr_note_gu = (
        "ડિલિવરી એડ્રેસ હજી બદલી શકાય છે."
        if info["can_edit_address"]
        else "ઓર્ડર ડિસ્પેચ થઈ ગયો હોવાથી એડ્રેસ લોક છે."
    )
    addr_note_hi = (
        "आप अभी डिलीवरी एड्रेस बदल सकते हैं।"
        if info["can_edit_address"]
        else "ऑर्डर डिस्पैच हो चुका है, एड्रेस अब बदला नहीं जा सकता।"
    )
    addr_note_en = (
        "You can still edit the delivery address."
        if info["can_edit_address"]
        else "Already dispatched, so address is locked."
    )
    body = _msg(
        lang,
        f"📦 Order #{order.id} — Status: {info['order_status']}\n"
        f"🚚 {info['eta_text']}\n"
        f"📍 {info['current_location_note']}\n"
        f"ℹ️ {addr_note_gujlish}",
        gu=f"📦 ઓર્ડર #{order.id} — સ્ટેટસ: {info['order_status']}\n"
        f"🚚 {info['eta_text']}\n"
        f"📍 {info['current_location_note']}\n"
        f"ℹ️ {addr_note_gu}",
        hi=f"📦 ऑर्डर #{order.id} — स्टेटस: {info['order_status']}\n"
        f"🚚 {info['eta_text']}\n"
        f"📍 {info['current_location_note']}\n"
        f"ℹ️ {addr_note_hi}",
        en=f"📦 Order #{order.id} — Status: {info['order_status']}\n"
        f"🚚 {info['eta_text']}\n"
        f"📍 {info['current_location_note']}\n"
        f"ℹ️ {addr_note_en}",
    )
    links = [{"label": f"Track Order #{order.id}", "url": f"/track-order/{order.id}/"}]
    if info["order_status"] not in ("Delivered", "Cancelled"):
        links.append({"label": "Cancel / Refunds", "url": f"/refunds/?order_id={order.id}"})
    return {"reply": _add_followup(body, lang), "intent": "track_order", "action_links": links}


def _suggest_products_for_purpose(purpose_text, lang):
    """Pick 2-3 live in-stock products matching customer's goal."""
    low = (purpose_text or "").lower()
    in_stock = new_products.objects.filter(stock_qty__gt=0).select_related("category")

    if any(k in low for k in ("juice", "ras", "smoothie", "drink")):
        picks = ["Sweet Lime", "Pomegranate", "Watermelon", "Apple", "Grapes"]
        label_gu = "Fresh Juice"
    elif any(k in low for k in ("salad", "diet", "kacho", "kachu", "bowl")):
        picks = ["Broccoli", "Carrots", "Avocado", "Cabbages", "Beets"]
        label_gu = "Fresh Salad"
    elif any(k in low for k in ("fast", "upvas", "vrat", "farali")):
        picks = ["Dates", "Apple", "Pomegranate", "Coconut", "Custard Apple"]
        label_gu = "Fasting / Upvas"
    elif any(k in low for k in ("kid", "child", "balak", "bachha")):
        picks = ["Strawberry", "Apple", "Mango", "Grapes", "chiku"]
        label_gu = "Kids Favorite"
    elif any(k in low for k in ("gift", "gifting", "bhet", "wedding", "weekly", "basket")):
        picks = ["Dragon Fruit", "Blueberry", "Kiwi", "Apple", "Mango"]
        label_gu = "Premium Gift / Weekly Basket"
    else:
        picks = ["Apple", "Pomegranate", "Avocado", "Carrots"]
        label_gu = "Popular Fresh Picks"

    found_qs = {p.products_name.lower(): p for p in in_stock if p.products_name.lower() in [n.lower() for n in picks]}
    chosen = [found_qs[name.lower()] for name in picks if name.lower() in found_qs][:3]
    if len(chosen) < 3:
        for extra in in_stock[:5]:
            if extra not in chosen:
                chosen.append(extra)
            if len(chosen) == 3:
                break

    lines = [f"{i+1}) {p.products_name} — ₹{p.products_price}/kg ({p.display_season})" for i, p in enumerate(chosen)]
    body = _msg(
        lang,
        f"🍎 {label_gu} mate aa live fresh items best 6e:\n" + "\n".join(lines),
        gu=f"🍎 {label_gu} માટે આ તાજા વિકલ્પો શ્રેષ્ઠ છે:\n" + "\n".join(lines),
        hi=f"🍎 {label_gu} के लिए ये ताज़ा आइटम सबसे अच्छे हैं:\n" + "\n".join(lines),
        en=f"🍎 Top fresh picks for {label_gu}:\n" + "\n".join(lines),
    )
    return {
        "reply": _add_followup(body, lang),
        "intent": "product_suggest",
        "product_cards": [_serialize_product_card(p) for p in chosen],
        "action_links": [{"label": "Browse All Fresh", "url": "/shop"}],
    }


def _optional_gemini_reply(message, lang, live_context):
    """Use Gemini REST API only when GEMINI_API_KEY env var is configured; returns None otherwise."""
    api_key = (getattr(settings, "GEMINI_API_KEY", "") or os.environ.get("GEMINI_API_KEY", "")).strip()
    if not api_key:
        return None
    try:
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-2.5-flash:generateContent?key={api_key}"
        )
        prompt = (
            f"{FRUITY_SYSTEM_PROMPT}\n\n"
            f"Live Store Snapshot:\n{live_context}\n\n"
            f"Customer Language Hint: {lang}\nCustomer Message: {message}\nReply:"
        )
        resp = requests.post(
            url,
            json={"contents": [{"parts": [{"text": prompt}]}]},
            timeout=6,
        )
        if resp.status_code == 200:
            data = resp.json()
            text = (
                data.get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "")
                .strip()
            )
            if text:
                return text
    except Exception:
        return None
    return None


def _build_live_snapshot_for_llm():
    """Compact JSON-like text snapshot from DB so optional LLM never invents data."""
    prods = new_products.objects.select_related("category").order_by("-is_bestseller", "-is_trending", "id")[:80]
    items = [
        f"{p.products_name} ({p.category.name}): ₹{p.products_price}/kg, "
        f"{'In Stock' if p.is_in_stock else 'Sold Out'}, Season={p.display_season}"
        for p in prods
    ]
    total_count = new_products.objects.count()
    coupons = _get_active_public_coupons()
    c_str = ", ".join(f"{c.name} (₹{c.price_off} off on ₹{c.min_cart_value}+)" for c in coupons) or "None active right now"
    return f"Total Live Products: {total_count}\nActive Coupons: {c_str}\nLive Products Sample:\n" + "\n".join(items)


def _has_word(low, *terms):
    """Return True when any word/phrase appears with proper word boundaries (avoids 'cod' matching 'code')."""
    return any(re.search(rf"\b{re.escape(t)}\b", low) for t in terms)


def _set_bot_session(request, preferred_lang, active_lang, step=None, **extra):
    """Persist multi-turn bot step and explicit user language preference."""
    state = {"lang": active_lang, "preferred_lang": preferred_lang or "auto"}
    if step:
        state["step"] = step
    state.update(extra)
    request.session["fruity_state"] = state


def process_fruity_message(request, message, uploaded_photo=None, preferred_lang=None):
    """Process one user message through Fruity's guardrails, live DB lookups, and guided flows."""
    raw_msg = (message or "").strip()
    session_state = request.session.get("fruity_state") or {}
    req_pref = (preferred_lang or "").strip().lower()
    if req_pref in ("auto", "gu", "gujlish", "hi", "en"):
        active_pref = req_pref
    else:
        active_pref = (session_state.get("preferred_lang") or "auto").lower()

    prior_lang = session_state.get("lang") or "en"
    if active_pref in ("gu", "gujlish", "hi", "en"):
        lang = active_pref
    else:
        lang = detect_language(raw_msg, fallback_lang=prior_lang)

    user_id = request.session.get("user_id")
    user_obj = app_user.objects.filter(id=user_id).first() if user_id else None

    result = {
        "reply": "",
        "lang": lang,
        "preferred_lang": active_pref,
        "intent": "general",
        "quick_replies": [],
        "product_cards": [],
        "action_links": [],
        "state": None,
        "needs_photo": False,
    }
    needs_review = False
    order_ref = ""

    # 1. Empty input
    if not raw_msg and not uploaded_photo:
        reply = _msg(
            lang,
            "Namaste! Hu Fruity 🍎 Tamne fruit prices, delivery, tracking ke order ma madad kari saku!",
            gu="નમસ્તે! હું Fruity છું 🍎 તમને તાજા ફળ/શાકભાજીના ભાવ, ડિલિવરી, ટ્રેકિંગ કે ઓર્ડરમાં મદદ કરી શકું!",
            hi="नमस्ते! मैं Fruity हूँ 🍎 ताज़े फल, सब्ज़ी के दाम, डिलीवरी या ऑर्डर ट्रैकिंग में मदद के लिए पूछें!",
            en="Hi! I'm Fruity 🍎 Ask me about fresh prices, delivery, tracking, or offers!",
        )
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup(reply, lang)
        result["intent"] = "greeting"
        result["quick_replies"] = [
            "Aaje kayu fruit fresh 6e?",
            "Delivery charge ketlo 6e?",
            "COD chale?",
            "Order cancel karvo 6e",
        ]
        return result

    # 2. Sensitive credential protection (Rule 5)
    if _contains_sensitive_data(raw_msg):
        reply = _msg(
            lang,
            "🔒 Suraksha mate please card number, CVV, OTP ke password ahi chat ma na lakho!\n"
            "Fruity kadhi pan OTP/Card details mangtu nathi. Payment khali Checkout par encrypted Razorpay thi j karo.",
            gu="🔒 સુરક્ષા માટે કૃપા કરીને કાર્ડ નંબર, CVV, OTP કે પાસવર્ડ અહીં ચેટમાં ન લખો!\n"
            "Fruity ક્યારેય OTP કે કાર્ડ વિગતો માંગતું નથી. પેમેન્ટ માત્ર Checkout પર જ કરો.",
            hi="🔒 सुरक्षा के लिए कृपया कार्ड नंबर, CVV, OTP या पासवर्ड यहाँ चैट में शेयर न करें!\n"
            "पेमेंट सिर्फ Checkout पर सुरक्षित Razorpay गेटवे से करें।",
            en="🔒 For your security, never share card numbers, CVVs, OTPs, or passwords in chat!\n"
            "Fruity never asks for credentials. Only enter payment info on the encrypted Razorpay checkout.",
        )
        result["reply"] = _add_followup(reply, lang)
        result["intent"] = "security_guardrail"
        _set_bot_session(request, active_pref, lang)
        _save_question_log(request, user_obj, raw_msg, lang, "security_guardrail", result["reply"], False, redacted=True)
        return result

    low = _normalize_multilingual(raw_msg)

    # 3. Check Multi-Turn Pending State BEFORE general routing (1 question at a time!)
    step = session_state.get("step")
    if step == "awaiting_pincode":
        pin = _extract_pincode(raw_msg)
        if pin:
            handled = _handle_pincode_reply(pin, lang)
            result.update(handled)
            _set_bot_session(request, active_pref, lang)
            log = _save_question_log(request, user_obj, raw_msg, lang, result["intent"], result["reply"], False)
            result["log_id"] = log.id
            return result
        if any(city in low for city in ("ahmedabad", "amdavad")):
            handled = _handle_pincode_reply("380009", lang)
            result.update(handled)
            _set_bot_session(request, active_pref, lang)
            log = _save_question_log(request, user_obj, raw_msg, lang, result["intent"], result["reply"], False)
            result["log_id"] = log.id
            return result

    if step == "awaiting_order_id":
        oid = _extract_order_id(raw_msg)
        if oid:
            handled = _handle_tracking_lookup(oid, user_id, lang)
            result.update(handled)
            _set_bot_session(request, active_pref, lang)
            log = _save_question_log(request, user_obj, raw_msg, lang, "track_order", result["reply"], False, order_ref=str(oid))
            result["log_id"] = log.id
            return result

    if step == "awaiting_complaint_order":
        oid = _extract_order_id(raw_msg)
        if oid or uploaded_photo or len(low) > 6:
            order_ref = str(oid) if oid else ""
            if oid and len(re.sub(r"[#\d\sorderid]", "", low)) < 4 and not uploaded_photo:
                reply = _msg(
                    lang,
                    f"Order #{oid} note karyo 6e 🙏 Have please kharab/damage item ni short vigat ane photo attach karo (jo hoy to).",
                    gu=f"ઓર્ડર #{oid} નોંધાયો છે 🙏 હવે કૃપા કરીને ખરાબ વસ્તુની ટૂંકી વિગત અને ફોટો મોકલો.",
                    hi=f"ऑर्डर #{oid} नोट हो गया है 🙏 अब कृपया खराब आइटम की छोटी जानकारी और फोटो भेजें।",
                    en=f"Noted Order #{oid} 🙏 Please share a brief description of the issue and attach a photo if available.",
                )
                _set_bot_session(request, active_pref, lang, step="awaiting_complaint_detail", order_ref=order_ref)
                result["reply"] = reply
                result["intent"] = "complaint"
                result["needs_photo"] = True
                result["state"] = "awaiting_complaint_detail"
                log = _save_question_log(request, user_obj, raw_msg, lang, "complaint", reply, False, order_ref=order_ref)
                result["log_id"] = log.id
                return result
            step = "awaiting_complaint_detail"

    if step == "awaiting_complaint_detail":
        order_ref = session_state.get("order_ref") or str(_extract_order_id(raw_msg) or "")
        reply = _finalize_complaint(request, user_obj, raw_msg, order_ref, uploaded_photo, lang)
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup(reply, lang)
        result["intent"] = "complaint_submitted"
        result["action_links"] = [
            {"label": "Refunds & Replacement", "url": f"/refunds/{'?order_id=' + order_ref if order_ref else ''}"},
            {"label": "Contact Page", "url": "/contact"},
        ]
        log = _save_question_log(
            request, user_obj, raw_msg or "[Complaint Photo]", lang, "complaint_submitted",
            result["reply"], True, order_ref=order_ref, photo=uploaded_photo
        )
        result["log_id"] = log.id
        return result

    if step == "awaiting_purpose":
        if any(k in low for k in ("juice", "ras", "smoothie", "salad", "diet", "fast", "upvas", "vrat", "kid", "child", "gift", "weekly", "basket")):
            handled = _suggest_products_for_purpose(raw_msg, lang)
            result.update(handled)
            _set_bot_session(request, active_pref, lang)
            log = _save_question_log(request, user_obj, raw_msg, lang, "product_suggest", result["reply"], False)
            result["log_id"] = log.id
            return result

    # 4. Off-topic & Prompt-injection Guardrail (Rule 3)
    if any(k in low for k in OFF_TOPIC_KEYWORDS):
        reply = _msg(
            lang,
            "Hu Fruitables no Fruity assistant chhu 🍓 Tame mane fresh fruits, vegetables, bhav, delivery ke order tracking vishe puchhi sako 6o!",
            gu="હું Fruitables નો Fruity આસિસ્ટન્ટ છું 🍓 તમે મને તાજા ફળ, શાકભાજી, ભાવ, ડિલિવરી કે ઓર્ડર ટ્રેકિંગ વિશે પૂછી શકો છો!",
            hi="मैं Fruitables का असिस्टेंट Fruity हूँ 🍓 आप मुझसे ताज़े फल, सब्ज़ी, दाम, डिलीवरी या ऑर्डर के बारे में पूछ सकते हैं!",
            en="I'm Fruity, Fruitables' grocery assistant 🍓 Let's stick to fresh fruits, veggies, pricing, delivery, or your orders!",
        )
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup(reply, lang)
        result["intent"] = "off_topic"
        result["quick_replies"] = ["Aaje kayu fruit fresh 6e?", "Delivery charge ketlo 6e?"]
        log = _save_question_log(request, user_obj, raw_msg, lang, "off_topic", result["reply"], True)
        result["log_id"] = log.id
        return result

    # 5. Medical Advice Guardrail (Rule 2)
    if any(k in low for k in MEDICAL_KEYWORDS) and "custard apple" not in low:
        reply = _msg(
            lang,
            "🩺 Fruitables na fresh fruits ane vegetables natural vitamins ane fiber thi bharpur hoy 6e.\n"
            "Pan diabetes, BP, allergy ke medical diet mate please tamara doctor ke dietitian ni salah jarur lo.",
            gu="🩺 Fruitables ના તાજા ફળો અને શાકભાજી કુદરતી વિટામિન્સ અને ફાઇબરથી ભરપૂર છે.\n"
            "પરંતુ ડાયાબિટીસ, BP, એલર્જી કે મેડિકલ ડાયટ માટે કૃપા કરીને તમારા ડૉક્ટર (Doctor) કે ડાયેટિશિયનની સલાહ જરૂર લો.",
            hi="🩺 Fruitables के ताज़े फल और सब्ज़ियाँ प्राकृतिक विटामिन और फाइबर देते हैं।\n"
            "लेकिन डायबिटीज़, एलर्जी या किसी मेडिकल समस्या के लिए कृपया अपने Doctor या डाइटिशियन से सलाह लें।",
            en="🩺 Fresh fruits and veggies offer natural vitamins and fiber for daily wellness.\n"
            "However, for diabetes, allergies, pregnancy, or medical diets, please consult your doctor or dietitian.",
        )
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup(reply, lang)
        result["intent"] = "medical_guardrail"
        log = _save_question_log(request, user_obj, raw_msg, lang, "medical_guardrail", result["reply"], False)
        result["log_id"] = log.id
        return result

    # 6. Greetings (handles multi-word greetings & Indic normalized forms while letting "Hello, gajar?" route to product lookup)
    _greet_tokens = re.findall(r"[a-z\u0A80-\u0AFF\u0900-\u097F]+", low)
    _GREET_SET = {
        "hi", "hii", "hiii", "hello", "helloo", "hey", "heyy", "namaste", "namaskar",
        "kem", "cho", "chho", "majama", "good", "morning", "afternoon", "evening",
        "su", "chale", "kya", "haal", "hru", "નમસ્તે", "કેમ", "છો", "મજામાં", "नमस्ते", "नमस्कार",
    }
    if _greet_tokens and len(_greet_tokens) <= 6 and all(t in _GREET_SET for t in _greet_tokens):
        reply = _msg(
            lang,
            "Namaste! Hu Fruity 🍎 Taja fruits/veggies na live bhav, Gujarati-Hindi produce search, delivery check, order tracking ke store guide mate puchho!",
            gu="નમસ્તે! હું Fruity છું 🍎 તાજા ફળ/શાકભાજીના લાઈવ ભાવ, ડિલિવરી ચેક, ઓર્ડર ટ્રેકિંગ કે સ્ટોર ગાઈડ માટે પૂછો!",
            hi="नमस्ते! मैं Fruity हूँ 🍎 ताज़े फल/सब्ज़ी के लाइव दाम, डिलीवरी या ऑर्डर ट्रैकिंग के लिए पूछें!",
            en="Hello! I'm Fruity 🍎 Ask me for live prices, delivery pincodes, order tracking, or storage tips!",
        )
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup(reply, lang)
        result["intent"] = "greeting"
        result["quick_replies"] = [
            "Aaje kayu fruit fresh 6e?",
            "Delivery charge ketlo 6e?",
            "COD chale?",
            "Fruit kharab nikle to?",
        ]
        log = _save_question_log(request, user_obj, raw_msg, lang, "greeting", result["reply"], False)
        result["log_id"] = log.id
        return result

    # 7. Complaint / Rotten / Damaged / Wrong Item / Angry Customer (Rule 4)
    if uploaded_photo or any(
        k in low
        for k in (
            "kharab", "sadel", "sad6el", "rotten", "spoiled", "spoil", "damaged", "damage",
            "bad fruit", "wrong item", "wrong order", "missing item", "bakwas", "worst", "complaint", "angry"
        )
    ):
        oid = _extract_order_id(raw_msg)
        if oid and uploaded_photo:
            reply = _finalize_complaint(request, user_obj, raw_msg, str(oid), uploaded_photo, lang)
            _set_bot_session(request, active_pref, lang)
            result["reply"] = _add_followup(reply, lang)
            result["intent"] = "complaint_submitted"
            log = _save_question_log(
                request, user_obj, raw_msg, lang, "complaint_submitted", result["reply"], True, order_ref=str(oid), photo=uploaded_photo
            )
            result["log_id"] = log.id
            return result

        if oid:
            reply = _msg(
                lang,
                f"Kharekhar maaf karjo! 🙏 Order #{oid} ma aaveli taklif badal ame dilgir chhie.\n"
                f"24 kalak ma replace/refund mate please niche thi kharab item ni short vigat ane photo attach karo (ke {STORE_FACTS['phone']} par sampark karo).",
                gu=f"માફ કરશો! 🙏 ઓર્ડર #{oid} માં આવેલી તકલીફ બદલ અમને દુઃખ છે.\n"
                f"24 કલાકમાં રિપ્લેસમેન્ટ/રિફંડ માટે ખરાબ વસ્તુની વિગત અને ફોટો નીચેથી અટેચ કરો (અથવા {STORE_FACTS['phone']} પર કૉલ કરો).",
                hi=f"माफ़ी चाहते हैं! 🙏 ऑर्डर #{oid} में हुई समस्या के लिए हमें खेद है।\n"
                f"24 घंटे में रिप्लेसमेंट/रिफंड के लिए आइटम की जानकारी और फोटो नीचे से भेजें (या {STORE_FACTS['phone']} पर कॉल करें)।",
                en=f"I'm really sorry about the issue with Order #{oid}! 🙏\n"
                f"Please share a quick description + attach a photo below for a 24h replacement/refund review (or call {STORE_FACTS['phone']}).",
            )
            _set_bot_session(request, active_pref, lang, step="awaiting_complaint_detail", order_ref=str(oid))
            result["state"] = "awaiting_complaint_detail"
            result["needs_photo"] = True
            order_ref = str(oid)
        else:
            reply = _msg(
                lang,
                f"Kharekhar maaf karjo! 🙏 Kharab/wrong item mate ame turant madad karishu (24 kalak policy).\n"
                f"Step 1: Tamaro Order ID lakhi apsho? (Ke direct call karo: {STORE_FACTS['phone']})",
                gu=f"ખરેખર માફ કરશો! 🙏 ખરાબ વસ્તુ માટે અમે 24 કલાકમાં મદદ કરીએ છીએ.\n"
                f"કૃપા કરીને તમારો Order ID લખશો? (અથવા સીધો કૉલ કરો: {STORE_FACTS['phone']})",
                hi=f"बहुत माफ़ी चाहते हैं! 🙏 खराब/गलत आइटम पर 24 घंटे में रिप्लेसमेंट या रिफंड मिलता है।\n"
                f"कृपया पहले अपना Order ID बताएं? (या कॉल करें: {STORE_FACTS['phone']})",
                en=f"I'm so sorry you received a damaged/wrong item! 🙏 We offer 24-hour replacement or 100% Wallet / 30-day Bank refund.\n"
                f"First, could you share your Order ID? (Or call {STORE_FACTS['phone']})",
            )
            _set_bot_session(request, active_pref, lang, step="awaiting_complaint_order")
            result["state"] = "awaiting_complaint_order"
            result["needs_photo"] = True

        result["reply"] = reply
        result["intent"] = "complaint"
        result["action_links"] = [{"label": "Refunds Policy", "url": "/refunds/"}]
        log = _save_question_log(request, user_obj, raw_msg, lang, "complaint", reply, True, order_ref=order_ref)
        result["log_id"] = log.id
        return result

    # 8. Payment Failed / Amount Deducted
    if any(k in low for k in ("fail", "deduct", "kapai", "kapaai", "cut", "pending payment", "paisa")):
        reply = _msg(
            lang,
            f"Maaf karjo 🙏 Jo payment fail thay ane paisa kapai jay to chinta na karsho:\n"
            f"1) Incomplete transaction bank dwara auto-reverse thay 6e, athva Refunds page par verify kari Instant Wallet / 30 divas ma bank refund male 6e.\n"
            f"2) Order ID saathe {STORE_FACTS['phone']} ke {STORE_FACTS['email']} par sampark karo.",
            gu=f"માફ કરશો 🙏 પેમેન્ટ ફેલ થાય અને પૈસા કપાઈ જાય તો ચિંતા ન કરશો:\n"
            f"1) અધૂરું ટ્રાન્ઝેક્શન બેંક દ્વારા ઓટો-રિવર્સ થાય છે અથવા Refunds પર Instant Wallet / 30 દિવસમાં બેંક રિફંડ મળે છે.\n"
            f"2) Order ID સાથે {STORE_FACTS['phone']} કે {STORE_FACTS['email']} પર સંપર્ક કરો.",
            hi=f"माफ़ी चाहते हैं 🙏 अगर पेमेंट फेल हो जाए और पैसे कट जाएं तो चिंता न करें:\n"
            f"1) अधूरा पेमेंट बैंक द्वारा ऑटो-रिवर्स होता है या Refunds में Instant Wallet / 30 दिन में बैंक रिफंड मिलता है।\n"
            f"2) Order ID के साथ {STORE_FACTS['phone']} या {STORE_FACTS['email']} पर संपर्क करें।",
            en=f"Sorry about the payment hiccup! 🙏\n"
            f"1) Incomplete payments auto-reverse via your bank/Razorpay, or eligible orders get Instant Wallet / 30-day Bank refunds.\n"
            f"2) Share your Order ID at {STORE_FACTS['phone']} or {STORE_FACTS['email']}.",
        )
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup(reply, lang)
        result["intent"] = "payment_failed"
        result["action_links"] = [{"label": "Check Refunds", "url": "/refunds/"}]
        log = _save_question_log(request, user_obj, raw_msg, lang, "payment_failed", result["reply"], False)
        result["log_id"] = log.id
        return result

    # 9. Product-specific Live Catalog Queries (price, stock, origin, benefits, variant weights, recipe for all named produce)
    matched_prods, missing_prods, all_prods = _find_catalog_matches(low)
    is_storage_q = any(k in low for k in ("store", "storage", "rakhvu", "rakho", "fridge", "pakelu", "ripe", "ovkhvu", "olkhvu"))
    is_origin_q = any(
        k in low
        for k in ("kya thi", "where from", "come from", "grown", "origin", "kahan se", "harvest", "farm", "aave 6e", "aave chhe")
    )
    is_recipe_q = any(k in low for k in ("recipe", "banavi", "banavu", "cook", "dish", "eat"))
    is_benefit_q = any(
        k in low
        for k in ("benefit", "benefits", "fayda", "faydo", "fayde", "gun", "labh", "healthy", "vitamin", "vitamins", "nutrition", "protein", "iron", "fiber", "calories")
    )
    is_weight_q = any(k in low for k in ("250g", "500g", "1kg", "weight", "vajan", "gram", "grams", "pack", "packet", "variant"))

    if (matched_prods or missing_prods) and not is_storage_q:
        lines = []
        cards = []
        for p in matched_prods[:3]:
            if not p.is_in_stock:
                stock_txt = _msg(lang, "Sold Out (refill 12:05 AM IST)", gu="સોલ્ડ આઉટ (રાત્રે 12:05 AM રિફિલ)", hi="स्टॉक खत्म (12:05 AM रिफिल)", en="Sold Out (refill 12:05 AM IST)")
            elif p.is_low_stock:
                stock_txt = _msg(lang, "Low Stock!", gu="ઓછો સ્ટોક!", hi="कम स्टॉक!", en="Low Stock!")
            else:
                stock_txt = _msg(lang, "In Stock ✅", gu="સ્ટોકમાં ઉપલબ્ધ ✅", hi="स्टॉक में उपलब्ध ✅", en="In Stock ✅")

            if is_origin_q:
                cards.append(_serialize_product_card(p))
                lines.append(f"🌱 {p.products_name}: {p.display_harvest_info} (Season: {p.display_season})")
            elif is_benefit_q:
                cards.append(_serialize_product_card(p))
                lines.append(
                    f"💚 {p.products_name} (₹{p.products_price}/kg • {stock_txt}): {p.display_health_benefits} (Season: {p.display_season})"
                )
            elif is_weight_q:
                card = _serialize_product_card(p)
                cards.append(card)
                var_txt = card.get("variants_text") or f"1kg: ₹{p.products_price}"
                lines.append(f"⚖️ {p.products_name} packs: {var_txt} • {stock_txt}")
            elif is_recipe_q:
                cards.append(_serialize_product_card(p))
                lines.append(
                    f"🥗 {p.products_name} (₹{p.products_price}/kg): {p.display_health_benefits} "
                    + _msg(
                        lang,
                        "Tame eno fresh salad, smoothie, soup ke light stir-fry/sabji banavi sako 6o!",
                        gu="તમે આનું ફ્રેશ સલાડ, સ્મૂધી, સૂપ કે શાક બનાવી શકો છો!",
                        hi="आप इसका ताज़ा सलाद, स्मूदी, सूप या सब्ज़ी बना सकते हैं!",
                        en="Great for fresh salads, smoothies, soups, or light stir-fries!",
                    )
                )
            else:
                cards.append(_serialize_product_card(p))
                lines.append(
                    f"🍏 {p.products_name} ({p.category.name}): ₹{p.products_price}/kg • {stock_txt} | Season: {p.display_season}"
                )
        for alias_used, canonical in missing_prods:
            sample_alt = [p for p in all_prods if p.is_in_stock][:2]
            if not cards:
                cards = [_serialize_product_card(p) for p in sample_alt]
            alt_names = ", ".join(p.products_name for p in sample_alt)
            lines.append(
                _msg(
                    lang,
                    f"ℹ️ '{canonical}' haal ma live catalogue ma listed nathi (Aa mate price/stock confirm nathi). Live alternatives: {alt_names}. Support: {STORE_FACTS['phone']}.",
                    gu=f"ℹ️ '{canonical}' હાલ લાઈવ કેટલોગમાં નથી (ભાવ/સ્ટોક કન્ફર્મ નથી). હાલના વિકલ્પો: {alt_names}. સપોર્ટ: {STORE_FACTS['phone']}.",
                    hi=f"ℹ️ '{canonical}' अभी लाइव कैटलॉग में नहीं है। उपलब्ध विकल्प: {alt_names}. सहायता: {STORE_FACTS['phone']}.",
                    en=f"ℹ️ '{canonical}' is not currently listed in our live catalogue. Available fresh picks instead: {alt_names}. Support: {STORE_FACTS['phone']}.",
                )
            )
            needs_review = True

        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup("\n".join(lines), lang)
        result["intent"] = "product_lookup"
        result["product_cards"] = cards
        result["action_links"] = [{"label": "Open Shop", "url": "/shop"}]
        log = _save_question_log(request, user_obj, raw_msg, lang, "product_lookup", result["reply"], needs_review)
        result["log_id"] = log.id
        return result

    # 10. Fresh today / Organic / Seasonal / Winter-Summer-Monsoon / Budget Under ₹100 / Trending / Categories
    _is_suggest_flow = any(k in low for k in ("suggest", "recommend", "su levu", "kya lu", "weekly basket"))
    if any(
        k in low
        for k in (
            "aaje kayu", "fresh today", "today fresh", "taaza", "seasonal", "season", "organic",
            "winter", "shiyalo", "sardi", "summer", "unalo", "garmi", "monsoon", "chomasu", "barish",
            "under 100", "below 100", "under ₹100", "sastu", "sasta", "budget", "cheapest",
            "trending", "bestseller", "best seller", "popular", "top selling", "vadhare vechay",
        )
    ) or (
        not _is_suggest_flow
        and _has_word(low, "category", "categories", "exotic", "leafy", "herbs", "juicy", "shakbhaji", "sabji", "vegetables", "ketla product", "how many product", "kitne product", "total product", "catalog", "menu")
    ):
        in_stock = new_products.objects.filter(stock_qty__gt=0).select_related("category")
        if "organic" in low:
            picks = list(in_stock.filter(category__name__icontains="Organic")[:4])
            intro = _msg(
                lang,
                "🌿 Fruitables par certified Organic Products section 6e! Live organic items:",
                gu="🌿 Fruitables પર Organic Products ઉપલબ્ધ છે! લાઈવ ઓર્ગેનિક આઈટમ્સ:",
                hi="🌿 Fruitables पर Organic Products उपलब्ध हैं! लाइव आइटम:",
                en="🌿 Yes, we carry an Organic Products collection! Currently in stock:",
            )
            action = {"label": "Organic Filter", "url": "/shop"}
        elif any(k in low for k in ("winter", "shiyalo", "sardi")):
            picks = list(in_stock.filter(Q(season_tag="winter") | Q(season__icontains="Winter")).order_by("-is_trending", "-is_bestseller", "id")[:4])
            intro = _msg(
                lang,
                "❄️ Winter (Shiyalo) Special Fresh Harvest:",
                gu="❄️ શિયાળાના ખાસ તાજા ફળ અને શાકભાજી:",
                hi="❄️ सर्दियों (Winter) के ताज़ा फल और सब्ज़ियाँ:",
                en="❄️ Fresh Winter Specials currently in stock:",
            )
            action = {"label": "Browse Shop", "url": "/shop"}
        elif any(k in low for k in ("summer", "unalo", "garmi")):
            picks = list(in_stock.filter(Q(season_tag="summer") | Q(season__icontains="Summer")).order_by("-is_trending", "-is_bestseller", "id")[:4])
            intro = _msg(
                lang,
                "☀️ Summer (Unalo) Refreshing Picks:",
                gu="☀️ ઉનાળાના તાજા અને ઠંડક આપતા ફળ/શાક:",
                hi="☀️ गर्मियों (Summer) के ताज़ा और ठंडे फल:",
                en="☀️ Refreshing Summer Picks currently in stock:",
            )
            action = {"label": "Browse Shop", "url": "/shop"}
        elif any(k in low for k in ("monsoon", "chomasu", "barish")):
            picks = list(in_stock.filter(Q(season_tag="monsoon") | Q(season__icontains="Monsoon")).order_by("-is_trending", "-is_bestseller", "id")[:4])
            intro = _msg(
                lang,
                "🌧️ Monsoon (Chomasu) Fresh Picks:",
                gu="🌧️ ચોમાસાની તાજી પસંદગી:",
                hi="🌧️ मानसून स्पेशल ताज़ा फल और सब्ज़ियाँ:",
                en="🌧️ Fresh Monsoon Specials currently in stock:",
            )
            action = {"label": "Browse Shop", "url": "/shop"}
        elif any(k in low for k in ("under 100", "below 100", "under ₹100", "sastu", "sasta", "budget", "cheapest")):
            picks = list(in_stock.filter(products_price__lte=100).order_by("products_price", "-is_bestseller")[:4])
            intro = _msg(
                lang,
                "💸 ₹100 thi ochha bhav na Budget Fresh Picks:",
                gu="💸 ₹100 થી ઓછા ભાવની તાજી વસ્તુઓ:",
                hi="💸 ₹100 से कम कीमत वाले ताज़ा आइटम:",
                en="💸 Fresh Budget Picks under ₹100/kg:",
            )
            action = {"label": "Shop Under ₹100", "url": "/shop"}
        elif any(k in low for k in ("trending", "bestseller", "best seller", "popular", "top selling", "vadhare vechay")):
            picks = list(in_stock.filter(Q(is_trending=True) | Q(is_bestseller=True)).order_by("-is_bestseller", "-is_trending", "id")[:4])
            intro = _msg(
                lang,
                "🔥 Atyare sau thi vadhare vechata & Trending Items:",
                gu="🔥 અત્યારે સૌથી વધુ વેચાતી અને ટ્રેન્ડિંગ આઈટમ્સ:",
                hi="🔥 अभी सबसे ज़्यादा बिकने वाले और ट्रेंडिंग आइटम:",
                en="🔥 Top Trending & Bestseller picks right now:",
            )
            action = {"label": "Trending in Shop", "url": "/shop"}
        elif _has_word(low, "exotic", "leafy", "herbs", "juicy", "shakbhaji", "sabji", "vegetables"):
            cat_kw = "Vegetables"
            if "exotic" in low:
                cat_kw = "Exotic"
            elif "leafy" in low:
                cat_kw = "Leafy"
            elif "herb" in low:
                cat_kw = "Herbs"
            elif "juicy" in low:
                cat_kw = "Juicy"
            picks = list(in_stock.filter(category__name__icontains=cat_kw).order_by("-is_trending", "id")[:4])
            if not picks:
                picks = list(in_stock[:4])
            intro = _msg(
                lang,
                f"🧺 {cat_kw} section ma aaje aa live fresh items available 6e:",
                gu=f"🧺 {cat_kw} કેટેગરીમાં આજે આ તાજી વસ્તુઓ ઉપલબ્ધ છે:",
                hi=f"🧺 {cat_kw} सेक्शन में आज के ताज़ा उपलब्ध आइटम:",
                en=f"🧺 Live items in stock under {cat_kw}:",
            )
            action = {"label": "Browse Shop", "url": "/shop"}
        elif _has_word(low, "category", "categories", "ketla product", "how many product", "kitne product", "total product", "catalog", "menu"):
            cat_counts = {}
            for prod_item in all_prods:
                cname = prod_item.category.name if prod_item.category else "Other"
                cat_counts[cname] = cat_counts.get(cname, 0) + 1
            cat_rows = [f"{cname} ({cnt})" for cname, cnt in sorted(cat_counts.items())]
            picks = list(in_stock.order_by("-is_bestseller", "-is_trending", "id")[:4])
            total_n = len(all_prods)
            cat_summary = ", ".join(cat_rows) if cat_rows else "Fruits, Vegetables, Organic"
            intro = _msg(
                lang,
                f"🛒 Store ma total {total_n} products 6e across categories: {cat_summary}.\n🔥 Top Picks:",
                gu=f"🛒 સ્ટોરમાં કુલ {total_n} વસ્તુઓ છે — કેટેગરી: {cat_summary}.\n🔥 ખાસ પસંદગી:",
                hi=f"🛒 स्टोर में कुल {total_n} आइटम उपलब्ध हैं — श्रेणियाँ: {cat_summary}.\n🔥 मुख्य आइटम:",
                en=f"🛒 We have {total_n} live products across: {cat_summary}.\n🔥 Popular right now:",
            )
            action = {"label": "Explore All Categories", "url": "/shop"}
        elif "season" in low:
            picks = list(
                in_stock.filter(
                    Q(season_tag__in=["winter", "summer", "monsoon"])
                    | Q(season__icontains="Winter")
                    | Q(season__icontains="Summer")
                    | Q(season__icontains="Monsoon")
                ).order_by("-is_trending", "-is_bestseller", "id")[:4]
            )
            intro = _msg(
                lang,
                "🌸 Live Seasonal Fruits & Veggies (stock roj 12:05 AM IST par refresh thay 6e):",
                gu="🌸 આજના તાજા સીઝનલ ફળ અને શાકભાજી:",
                hi="🌸 आज के ताज़ा सीज़नल फल और सब्ज़ियाँ:",
                en="🌸 Fresh Seasonal Produce in stock today:",
            )
            action = {"label": "Browse Seasonal", "url": "/shop"}
        else:
            pick_names = ["apple", "avocado", "mango", "strawberry", "broccoli", "carrots"]
            pick_q = Q(is_trending=True) | Q(is_bestseller=True)
            for pn in pick_names:
                pick_q |= Q(products_name__iexact=pn)
            picks = list(in_stock.filter(pick_q).order_by("-is_bestseller", "-is_trending", "id")[:4])
            if not picks:
                picks = list(in_stock[:4])
            intro = _msg(
                lang,
                "🧺 Aaje badha farm-fresh fruits & veggies live stock ma 6e! Top picks:",
                gu="🧺 આજે તાજા ફળો અને શાકભાજી સ્ટોકમાં ઉપલબ્ધ છે! ખાસ પસંદગી:",
                hi="🧺 आज के ताज़ा फल और सब्ज़ियाँ लाइव स्टॉक में हैं:",
                en="🧺 Today's farm-fresh highlights (refreshed daily at 12:05 AM IST):",
            )
            action = {"label": "Explore Shop", "url": "/shop"}

        item_lines = [f"• {p.products_name} — ₹{p.products_price}/kg ({p.display_season})" for p in picks]
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup(intro + "\n" + "\n".join(item_lines), lang)
        result["intent"] = "catalog_highlights"
        result["product_cards"] = [_serialize_product_card(p) for p in picks[:3]]
        result["action_links"] = [action]
        log = _save_question_log(request, user_obj, raw_msg, lang, "catalog_highlights", result["reply"], False)
        result["log_id"] = log.id
        return result

    # 11. Delivery Pincode / Charges / Same-day / Free Delivery (exclude "Cash on Delivery" queries)
    pin_direct = _extract_pincode(raw_msg)
    if pin_direct and (_has_word(low, "deliver", "delivery", "pincode", "pin code", "area", "pin", "pahonchse", "ship", "shipping") or "380" in low or "382" in low):
        handled = _handle_pincode_reply(pin_direct, lang)
        result.update(handled)
        log = _save_question_log(request, user_obj, raw_msg, lang, "delivery_check", result["reply"], False)
        result["log_id"] = log.id
        return result

    if _has_word(low, "delivery", "deliver", "shipping", "pincode", "pin code", "area", "same-day", "same day", "free delivery", "pahonchse", "charge", "charges") and not _has_word(low, "cash on delivery", "cod", "upi", "razorpay", "net banking", "netbanking"):
        reply = _msg(
            lang,
            f"🚚 Delivery Charge: ₹{STORE_FACTS['delivery_charge']} (₹{STORE_FACTS['free_delivery_above']}+ na order par FREE!).\n"
            f"⚡ Ahmedabad ma Instant Express (~{STORE_FACTS['instant_eta']}) ane same-day slots ({STORE_FACTS['slots']}) male 6e.\n"
            f"Tamaro 6-digit pincode lakho jethi hu confirm kari saku!",
            gu=f"🚚 ડિલિવરી ચાર્જ: ₹{STORE_FACTS['delivery_charge']} (₹{STORE_FACTS['free_delivery_above']}+ ના ઓર્ડર પર FREE!).\n"
            f"⚡ અમદાવાદમાં Instant Express (~{STORE_FACTS['instant_eta']}) અને સ્લોટ્સ ({STORE_FACTS['slots']}) ઉપલબ્ધ છે.\n"
            f"કૃપા કરીને તમારો 6-અંકનો પિનકોડ લખો જેથી હું વિસ્તાર કન્ફર્મ કરી શકું!",
            hi=f"🚚 डिलीवरी चार्ज: ₹{STORE_FACTS['delivery_charge']} (₹{STORE_FACTS['free_delivery_above']}+ पर FREE!).\n"
            f"⚡ अहमदाबाद में Express (~{STORE_FACTS['instant_eta']}) और स्लॉट्स ({STORE_FACTS['slots']}) उपलब्ध हैं।\n"
            f"अपना 6-अंकों का पिनकोड लिखें ताकि मैं आपका एरिया चेक कर सकूँ!",
            en=f"🚚 Delivery costs ₹{STORE_FACTS['delivery_charge']} below ₹{STORE_FACTS['free_delivery_above']}, and is FREE on ₹{STORE_FACTS['free_delivery_above']}+ orders!\n"
            f"⚡ Instant Express delivers across Ahmedabad in ~{STORE_FACTS['instant_eta']}, plus Morning/Afternoon/Evening slots.\n"
            f"What is your 6-digit pincode so I can verify your area?",
        )
        _set_bot_session(request, active_pref, lang, step="awaiting_pincode")
        result["reply"] = reply
        result["intent"] = "delivery_info"
        result["state"] = "awaiting_pincode"
        result["quick_replies"] = ["380009", "380015"]
        log = _save_question_log(request, user_obj, raw_msg, lang, "delivery_info", reply, False)
        result["log_id"] = log.id
        return result

    # 12. Order Tracking / Cancellation / Address Change
    if _has_word(low, "track", "tracking", "status", "pahoncho", "cancel", "address change", "edit address", "my order", "my orders"):
        oid = _extract_order_id(raw_msg)
        if oid:
            handled = _handle_tracking_lookup(oid, user_id, lang)
            result.update(handled)
            _set_bot_session(request, active_pref, lang)
            log = _save_question_log(request, user_obj, raw_msg, lang, "track_order", result["reply"], False, order_ref=str(oid))
            result["log_id"] = log.id
            return result

        if "cancel" in low or "address" in low:
            reply = _msg(
                lang,
                f"1) Cancel: Delivery pela Profile -> 'My Orders' ke Refunds page par Cancel button dabavo.\n"
                f"2) Address Change: Dispatch ('Out for Delivery') pela Track Order page par address edit thay 6e, ke {STORE_FACTS['phone']} par call karo.\n"
                f"Jo live status check karvo hoy to tamaro Order ID lakho!",
                gu=f"1) Cancel: ડિલિવરી પહેલાં Profile -> 'My Orders' કે Refunds પેજ પર Cancel દબાવો.\n"
                f"2) એડ્રેસ બદલો: 'Out for Delivery' પહેલાં Track Order પેજ પર એડ્રેસ બદલી શકાય છે, અથવા {STORE_FACTS['phone']} પર કૉલ કરો.\n"
                f"લાઈવ સ્ટેટસ જોવા તમારો Order ID લખો!",
                hi=f"1) Cancel: डिलीवरी से पहले 'My Orders' या Refunds पेज पर Cancel बटन दबाएं।\n"
                f"2) एड्रेस बदलें: 'Out for Delivery' से पहले Track Order पेज से बदल सकते हैं, या {STORE_FACTS['phone']} पर कॉल करें।\n"
                f"लाइव स्टेटस के लिए अपना Order ID लिखें!",
                en=f"1) Cancel: Orders can be cancelled anytime before delivery on Profile -> 'My Orders' or Refunds.\n"
                f"2) Edit Address: Editable on your Track Order page before dispatch ('Out for Delivery'), or call {STORE_FACTS['phone']}.\n"
                f"Share your Order ID if you'd like me to check it now!",
            )
            action_links = [{"label": "My Orders", "url": "/all-orders/"}, {"label": "Refunds", "url": "/refunds/"}]
        else:
            reply = _msg(
                lang,
                "📦 Live tracking mate tamaro Order ID lakho (e.g. #257), ke 'My Orders' page par 4-stage live progress juo!",
                gu="📦 લાઈવ ઓર્ડર ટ્રેકિંગ માટે તમારો Order ID લખો (e.g. #257), કે 'My Orders' પેજ જુઓ!",
                hi="📦 लाइव ऑर्डर ट्रैकिंग के लिए अपना Order ID लिखें (e.g. #257), या 'My Orders' देखें!",
                en="📦 Please share your Order ID (e.g. #257) to check live status, or view 'My Orders'!",
            )
            action_links = [{"label": "My Orders", "url": "/all-orders/"}]

        _set_bot_session(request, active_pref, lang, step="awaiting_order_id")
        result["reply"] = reply
        result["intent"] = "tracking_cancel_guide"
        result["state"] = "awaiting_order_id"
        result["action_links"] = action_links
        log = _save_question_log(request, user_obj, raw_msg, lang, "tracking_cancel_guide", reply, False)
        result["log_id"] = log.id
        return result

    # 13. Payment Methods & COD
    if _has_word(low, "cod", "cash on delivery", "upi", "payment", "payments", "razorpay", "card", "cards", "net banking", "netbanking", "pay later", "paylater", "pay"):
        reply = _msg(
            lang,
            f"💳 Payment Options:\n"
            f"1) Cash on Delivery (COD): ₹{STORE_FACTS['cod_max_amount']} sudhi na Ahmedabad orders par available 6e.\n"
            f"2) Online (Razorpay): UPI, Credit/Debit Card, NetBanking, Pay Later ane Fruitables Wallet badha orders par chale 6e!",
            gu=f"💳 પેમેન્ટ વિકલ્પો:\n"
            f"1) Cash on Delivery (COD): ₹{STORE_FACTS['cod_max_amount']} સુધીના અમદાવાદ ઓર્ડર પર ઉપલબ્ધ છે.\n"
            f"2) ઓનલાઈન (Razorpay): UPI, કાર્ડ, નેટબેંકિંગ, Pay Later અને Fruitables Wallet બધા ઓર્ડર પર ચાલે છે!",
            hi=f"💳 पेमेंट के विकल्प:\n"
            f"1) Cash on Delivery (COD): ₹{STORE_FACTS['cod_max_amount']} तक के ऑर्डर पर उपलब्ध है।\n"
            f"2) ऑनलाइन (Razorpay): UPI, कार्ड, नेटबैंकिंग, Pay Later और Fruitables Wallet सभी ऑर्डर पर चलता है!",
            en=f"💳 Payment Methods:\n"
            f"1) Cash on Delivery (COD): Available on orders up to ₹{STORE_FACTS['cod_max_amount']}.\n"
            f"2) Online (Razorpay): UPI, Cards, NetBanking, Pay Later, plus Fruitables Wallet on all orders!",
        )
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup(reply, lang)
        result["intent"] = "payment_info"
        log = _save_question_log(request, user_obj, raw_msg, lang, "payment_info", result["reply"], False)
        result["log_id"] = log.id
        return result

    # 13b. Forgot Password / Login Help (never asks for OTP/password!)
    if any(k in low for k in ("forgot password", "reset password", "login issue", "cant login", "can't login", "sign in")):
        reply = _msg(
            lang,
            "🔐 Login mate '/login' ane password bhuli gaya ho to '/forgot_password/' par OTP verify kari password reset kari sako 6o.\n"
            "Note: Chat ma kadhi pan OTP ke password na lakho!",
            gu="🔐 લોગિન માટે '/login' અને પાસવર્ડ રીસેટ માટે '/forgot_password/' પર ઈમેઈલ OTP દ્વારા રીસેટ કરો.\n"
            "નોંધ: ચેટમાં ક્યારેય OTP કે પાસવર્ડ શેર ન કરો!",
            hi="🔐 लॉगिन के लिए '/login' और पासवर्ड रीसेट के लिए '/forgot_password/' पर जाएं।\n"
            "ध्यान दें: चैट में कभी भी OTP या पासवर्ड शेयर न करें!",
            en="🔐 Use '/login' to sign in, or '/forgot_password/' to reset your password safely via email OTP.\n"
            "Note: Never share your OTP or password here in chat!",
        )
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup(reply, lang)
        result["intent"] = "account_help"
        result["action_links"] = [{"label": "Login / Reset", "url": "/forgot_password/"}]
        log = _save_question_log(request, user_obj, raw_msg, lang, "account_help", result["reply"], False)
        result["log_id"] = log.id
        return result

    # 14. Ordering Guide, Minimum Order & Coupon Location
    if any(k in low for k in ("order kevi", "how to order", "how do i order", "place order", "account", "minimum order", "add/remove", "cart")):
        reply = _msg(
            lang,
            f"🛒 Step-by-Step Order Guide:\n"
            f"1) Login/Register karo ane fruit/veggie select karo\n"
            f"2) Quantity & weight (250g/500g/1kg) choose karo\n"
            f"3) 'Add to Cart' dabavo (Cart page ma +/- ke Remove thay ane Coupon code apply thay!)\n"
            f"4) Checkout ma Address + Pincode nakhine Online/COD thi confirm karo!\n"
            f"ℹ️ Koi minimum order amount nathi (₹{STORE_FACTS['free_delivery_above']}+ par Free Delivery; max {STORE_FACTS['max_per_order']} units/item).",
            gu=f"🛒 ઓર્ડર કરવાની સરળ રીત:\n"
            f"1) Login/Register કરી ફળ કે શાકભાજી પસંદ કરો\n"
            f"2) વજન (250g/500g/1kg) પસંદ કરી 'Add to Cart' દબાવો\n"
            f"3) Cart પેજમાં વસ્તુ ઉમેરી/ઘટાડી શકાય અને Coupon લગાવી શકાય\n"
            f"4) Checkout માં એડ્રેસ + પિનકોડ નાખી Online/COD થી કન્ફર્મ કરો! (કોઈ મિનિમમ ઓર્ડર નથી).",
            hi=f"🛒 ऑर्डर करने के आसान स्टेप्स:\n"
            f"1) Login/Register करें और फल या सब्ज़ी चुनें\n"
            f"2) वज़न (250g/500g/1kg) चुनकर 'Add to Cart' करें\n"
            f"3) Cart में आइटम +/- करें और Coupon कोड लगाएं\n"
            f"4) Checkout पर एड्रेस + पिनकोड डालकर Online/COD से कन्फर्म करें! (कोई मिनिमम ऑर्डर नहीं)।",
            en=f"🛒 How to Order on Fruitables:\n"
            f"1) Sign in/Register & pick a fruit/veggie\n"
            f"2) Choose weight (250g/500g/1kg) & quantity -> Add to Cart\n"
            f"3) Adjust +/- or remove items & apply coupons on the Cart page\n"
            f"4) Enter Address + Pincode at Checkout -> Pay Online or COD (<=₹{STORE_FACTS['cod_max_amount']})!\n"
            f"ℹ️ No strict minimum order (max {STORE_FACTS['max_per_order']} units/item).",
        )
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup(reply, lang)
        result["intent"] = "order_guide"
        result["action_links"] = [{"label": "Go to Shop", "url": "/shop"}, {"label": "Open Cart", "url": "/cart/"}]
        log = _save_question_log(request, user_obj, raw_msg, lang, "order_guide", result["reply"], False)
        result["log_id"] = log.id
        return result

    # 15. Coupons / Offers / Bulk Orders
    if any(k in low for k in ("bulk", "hotel", "restaurant", "function", "wedding", "wholesale")):
        reply = _msg(
            lang,
            f"🎉 Hotel, restaurant ke wedding/function bulk orders mate:\n"
            f"Website par max {STORE_FACTS['max_per_order']} units/item order thay 6e. Bulk quantity & custom pricing mate please sidho sampark karo:\n"
            f"📞 {STORE_FACTS['phone']} | 📧 {STORE_FACTS['email']}",
            gu=f"🎉 હોટેલ, રેસ્ટોરન્ટ કે પ્રસંગના બલ્ક ઓર્ડર માટે:\n"
            f"વેબસાઇટ પર વધુમાં વધુ {STORE_FACTS['max_per_order']} યુનિટ્સ/આઈટમ ઓર્ડર થાય છે. બલ્ક ભાવ માટે સંપર્ક કરો:\n"
            f"📞 {STORE_FACTS['phone']} | 📧 {STORE_FACTS['email']}",
            hi=f"🎉 होटल, रेस्टोरेंट या शादी/फंक्शन के बल्क ऑर्डर के लिए:\n"
            f"ऑनलाइन प्रति आइटम सीमा {STORE_FACTS['max_per_order']} यूनिट है। बल्क रेट के लिए संपर्क करें:\n"
            f"📞 {STORE_FACTS['phone']} | 📧 {STORE_FACTS['email']}",
            en=f"🎉 For hotel, restaurant, or event bulk orders:\n"
            f"Online cart allows up to {STORE_FACTS['max_per_order']} units per item. Reach our team directly for wholesale bulk orders:\n"
            f"📞 {STORE_FACTS['phone']} | 📧 {STORE_FACTS['email']}",
        )
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup(reply, lang)
        result["intent"] = "bulk_order"
        result["action_links"] = [{"label": "Contact Form", "url": "/contact"}]
        log = _save_question_log(request, user_obj, raw_msg, lang, "bulk_order", result["reply"], False)
        result["log_id"] = log.id
        return result

    if _has_word(low, "coupon", "coupons", "offer", "offers", "discount", "promo", "code", "sale"):
        active_coupons = _get_active_public_coupons(user_id=user_id)
        if active_coupons:
            c_lines = [f"🏷️ {c.name} — ₹{c.price_off} OFF on ₹{c.min_cart_value}+" for c in active_coupons[:12]]
            reply = _msg(
                lang,
                "Aaje live offers (Cart page par 'Apply Coupon' box ma lagavo):\n" + "\n".join(c_lines) + f"\n➕ ₹{STORE_FACTS['free_delivery_above']}+ par Free Delivery!",
                gu="આજના લાઈવ કૂપન કોડ્સ (Cart પેજમાં લગાવો):\n" + "\n".join(c_lines) + f"\n➕ ₹{STORE_FACTS['free_delivery_above']}+ પર ફ્રી ડિલિવરી!",
                hi="आज के लाइव कूपन कोड (Cart पेज पर लगाएं):\n" + "\n".join(c_lines) + f"\n➕ ₹{STORE_FACTS['free_delivery_above']}+ पर फ्री डिलीवरी!",
                en="Active coupons right now (apply inside the Cart page):\n" + "\n".join(c_lines) + f"\n➕ Plus FREE Delivery at ₹{STORE_FACTS['free_delivery_above']}+!",
            )
        else:
            reply = _msg(
                lang,
                f"🏷️ Coupon code Cart page par 'Apply Coupon' box ma lagavay 6e. Haal ma koi active promo code listed nathi.\n"
                f"🚚 Pan ₹{STORE_FACTS['free_delivery_above']}+ na order par Delivery automatically FREE 6e!",
                gu=f"🏷️ કૂપન કોડ Cart પેજ પર 'Apply Coupon' માં લાગુ થાય છે. હાલમાં કોઈ પ્રોમો કોડ એક્ટિવ નથી.\n"
                f"🚚 ₹{STORE_FACTS['free_delivery_above']}+ ના ઓર્ડર પર ડિલિવરી આપમેળે FREE છે!",
                hi=f"🏷️ कूपन कोड Cart पेज पर लगाया जाता है। अभी कोई अतिरिक्त कूपन कोड सक्रिय नहीं है।\n"
                f"🚚 ₹{STORE_FACTS['free_delivery_above']}+ के ऑर्डर पर डिलीवरी बिल्कुल FREE है!",
                en=f"🏷️ Enter coupons inside the 'Apply Coupon' box on your Cart page (none are active in our live DB right now).\n"
                f"🚚 You automatically unlock FREE Delivery on ₹{STORE_FACTS['free_delivery_above']}+ orders!",
            )
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup(reply, lang)
        result["intent"] = "offers"
        result["action_links"] = [{"label": "View Cart", "url": "/cart/"}]
        log = _save_question_log(request, user_obj, raw_msg, lang, "offers", result["reply"], False)
        result["log_id"] = log.id
        return result

    # 16. Storage / Ripeness / Weekly Basket / Guided Suggestion Flow
    if is_storage_q:
        tips = []
        for p in matched_prods[:2]:
            tips.append(f"📦 {p.products_name}: {p.display_storage_tip}")
        if not tips or "kela" in low or "banana" in low or "pakelu" in low or "ovkhvu" in low or "olkhvu" in low:
            tips.append(
                _msg(
                    lang,
                    "🍌 Kela ane aam ne pakva sudhi room temperature par ane bija fruits thi alag rakho jethi jaldi pakai na jay.\n"
                    "🥭 Pakelu fruit halka haath thi thodu soft lage, mithi sughandh aave ane sundar rang hoy! Pakya pachhi aam fridge ma 3-4 divas rahe 6e.",
                    gu="🍌 કેળા અને કેરીને પાકવા સુધી રૂમ ટેમ્પરેચર પર બીજા ફળોથી અલગ રાખો જેથી જલ્દી બગડે નહીં.\n"
                    "🥭 પાકેલું ફળ હળવેથી દબાવતા સોફ્ટ લાગે અને મીઠી સુગંધ આવે છે!",
                    hi="🍌 केले और आम को पकने तक रूम टेम्परेचर पर और दूसरे फलों से अलग रखें।\n"
                    "🥭 पका हुआ फल हल्का दबाने पर नरम और मीठी खुशबू वाला होता है!",
                    en="🍌 Keep bananas and mangoes at room temperature away from other produce until ripe, then refrigerate ripe mangoes.\n"
                    "🥭 Ripe fruit gives slightly to gentle touch and smells naturally sweet and fragrant!",
                )
            )
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup("\n".join(tips), lang)
        result["intent"] = "storage_guide"
        log = _save_question_log(request, user_obj, raw_msg, lang, "storage_guide", result["reply"], False)
        result["log_id"] = log.id
        return result

    if any(k in low for k in ("weekly", "suggest", "recommend", "su levu", "kya lu", "gift", "salad", "juice", "fasting", "upvas")):
        if any(k in low for k in ("juice", "salad", "fast", "upvas", "kid", "gift", "weekly")):
            handled = _suggest_products_for_purpose(raw_msg, lang)
            result.update(handled)
            _set_bot_session(request, active_pref, lang)
            log = _save_question_log(request, user_obj, raw_msg, lang, "product_suggest", result["reply"], False)
            result["log_id"] = log.id
            return result

        reply = _msg(
            lang,
            "🥗 Choose karva ma madad karu! Tamare sha mate fruits/veggies joiye 6e?\n(Juice / Salad / Fasting / Kids / Gifting)",
            gu="🥗 પસંદગીમાં મદદ કરું! તમારે શા માટે ફળ/શાકભાજી જોઈએ છે?\n(Juice / Salad / Fasting / Kids / Gifting)",
            hi="🥗 चुनने में मदद करता हूँ! आपको किस लिए फल चाहिए?\n(Juice / Salad / Fasting / Kids / Gifting)",
            en="🥗 I'd love to recommend 2-3 fresh items! What's your purpose?\n(Juice, Salad, Fasting, Kids, or Gifting?)",
        )
        _set_bot_session(request, active_pref, lang, step="awaiting_purpose")
        result["reply"] = reply
        result["intent"] = "product_suggest_prompt"
        result["state"] = "awaiting_purpose"
        result["quick_replies"] = ["Juice", "Salad", "Fasting", "Kids", "Gifting"]
        log = _save_question_log(request, user_obj, raw_msg, lang, "product_suggest_prompt", reply, False)
        result["log_id"] = log.id
        return result

    # 17. Refund / Return Policy Query (without active angry complaint)
    if any(k in low for k in ("refund", "return", "replace", "replacement")):
        reply = _msg(
            lang,
            f"🔄 Fruitables Refund & Replacement Policy:\n"
            f"1) Kharab item hoy to 24 kalak ma Order ID + photo saathe report karo ({STORE_FACTS['phone']}).\n"
            f"2) Eligible Online cancellations par 100% Instant Fruitables Wallet Credit ke 30 divas ma Bank/UPI refund male 6e!",
            gu=f"🔄 Fruitables રિફંડ અને રિપ્લેસમેન્ટ પોલિસી:\n"
            f"1) ખરાબ વસ્તુ માટે 24 કલાકમાં Order ID + ફોટો સાથે જાણ કરો ({STORE_FACTS['phone']}).\n"
            f"2) ઓનલાઈન ઓર્ડર રદ કરવા પર 100% Instant Wallet અથવા 30 દિવસમાં બેંક રિફંડ મળે છે!",
            hi=f"🔄 Fruitables रिफंड और रिप्लेसमेंट पॉलिसी:\n"
            f"1) खराब आइटम के लिए 24 घंटे में Order ID + फोटो भेजें ({STORE_FACTS['phone']})।\n"
            f"2) पात्र ऑनलाइन ऑर्डर रद्द करने पर 100% Instant Wallet या 30 दिन में बैंक रिफंड मिलता है।",
            en=f"🔄 Fruitables Refund Policy:\n"
            f"1) Report spoiled/wrong produce within 24 hours with Order ID + photo ({STORE_FACTS['phone']}).\n"
            f"2) Eligible paid Online cancellations get 100% Instant Wallet Credit or 30-day Bank/UPI refund.",
        )
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup(reply, lang)
        result["intent"] = "refund_policy"
        result["action_links"] = [{"label": "Refunds Page", "url": "/refunds/"}]
        log = _save_question_log(request, user_obj, raw_msg, lang, "refund_policy", result["reply"], False)
        result["log_id"] = log.id
        return result

    # 17b. Website Features (Wallet Balance, Invoice PDF, Night Mode, Saved Address Presets, Reviews)
    if _has_word(low, "wallet"):
        bal_str = f"₹{user_obj.wallet_balance:.2f}" if user_obj else None
        reply = _msg(
            lang,
            f"👛 Fruitables Wallet: {(f'Tamaru live Wallet Balance {bal_str} 6e! ' if bal_str else '')}"
            f"Eligible Online cancellations par 100% Instant Wallet credit male 6e, je tame Checkout par vapri sako 6o!",
            gu=f"👛 Fruitables વોલેટ: {(f'તમારું લાઈવ વોલેટ બેલેન્સ {bal_str} છે! ' if bal_str else '')}"
            f"ઓનલાઈન ઓર્ડર રદ કરવા પર 100% Instant Wallet ક્રેડિટ મળે છે જે Checkout માં વાપરી શકાય છે!",
            hi=f"👛 Fruitables वॉलेट: {(f'आपका लाइव वॉलेट बैलेंस {bal_str} है! ' if bal_str else '')}"
            f"ऑनलाइन ऑर्डर रद्द करने पर 100% Instant Wallet क्रेडिट मिलता है!",
            en=f"👛 Fruitables Wallet: {(f'Your live wallet balance is {bal_str}! ' if bal_str else '')}"
            f"Eligible cancellations credit instantly to your Wallet and can be redeemed at Checkout.",
        )
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup(reply, lang)
        result["intent"] = "wallet_info"
        result["action_links"] = [{"label": "Refunds & Wallet", "url": "/refunds/"}]
        log = _save_question_log(request, user_obj, raw_msg, lang, "wallet_info", result["reply"], False)
        result["log_id"] = log.id
        return result

    if _has_word(low, "invoice", "receipt", "bill", "pdf"):
        reply = _msg(
            lang,
            "🧾 Order no GST/Bill PDF Invoice download karva Profile -> 'My Orders' (`/all-orders/`) ke Track Order page par 'Download Invoice' button dabavo!",
            gu="🧾 ઓર્ડરનું PDF બિલ/ઇન્વોઇસ ડાઉનલોડ કરવા Profile -> 'My Orders' પર જઈને 'Download Invoice' બટન દબાવો!",
            hi="🧾 ऑर्डर का PDF बिल डाउनलोड करने के लिए Profile -> 'My Orders' में जाकर 'Download Invoice' पर क्लिक करें!",
            en="🧾 You can download your official PDF Invoice anytime from Profile -> 'My Orders' or your Track Order page.",
        )
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup(reply, lang)
        result["intent"] = "invoice_help"
        result["action_links"] = [{"label": "My Orders", "url": "/all-orders/"}]
        log = _save_question_log(request, user_obj, raw_msg, lang, "invoice_help", result["reply"], False)
        result["log_id"] = log.id
        return result

    if any(k in low for k in ("night mode", "dark mode", "day mode", "theme")):
        reply = _msg(
            lang,
            "🌙 Top navbar ma Moon/Sun icon par click karine tame Day (Light) ke Night (Dark) mode switch kari sako 6o — tamari pasand automatic save rahe 6e!",
            gu="🌙 ઉપરના મેનુમાં Moon/Sun બટન દબાવીને તમે Day અને Night (Dark) મોડ બદલી શકો છો!",
            hi="🌙 ऊपर मेनू बार में Moon/Sun आइकन से आप Day और Night (Dark) मोड कभी भी बदल सकते हैं!",
            en="🌙 Click the Moon/Sun icon in the top navigation bar to switch between Crisp Day and Dark Night modes anytime — your preference stays saved!",
        )
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup(reply, lang)
        result["intent"] = "theme_help"
        log = _save_question_log(request, user_obj, raw_msg, lang, "theme_help", result["reply"], False)
        result["log_id"] = log.id
        return result

    if any(k in low for k in ("saved address", "location preset", "home office", "zomato", "swiggy", "work address", "preset")) or (
        _has_word(low, "review", "reviews", "rating")
    ):
        if _has_word(low, "review", "reviews", "rating"):
            reply = _msg(
                lang,
                "⭐ Koi pan product na Shop Detail page par 'Reviews' tab ma jaaine tame ratings vanchi sako 6o ane review submit kari sako 6o!",
                gu="⭐ કોઈપણ વસ્તુના Shop Detail પેજ પર 'Reviews' ટેબમાં જઈને તમે રિવ્યૂ વાંચી અને લખી શકો છો!",
                hi="⭐ किसी भी प्रोडक्ट के Shop Detail पेज पर 'Reviews' टैब में जाकर आप रेटिंग देख और लिख सकते हैं!",
                en="⭐ Open any product's Shop Detail page and switch to the 'Reviews' tab to read customer ratings or submit your own!",
            )
            action = [{"label": "Browse Shop", "url": "/shop"}]
            intent_name = "reviews_help"
        else:
            reply = _msg(
                lang,
                "📍 Checkout page par Swiggy/Zomato jeva Quick Address Presets ('Home', 'Office', 'Work', 'Other') 6e — khali select karta j address automatic bharai jay 6e!",
                gu="📍 Checkout પેજ પર 'Home', 'Office', 'Work' જેવા ક્વિક એડ્રેસ પ્રીસેટ્સ છે જે એક ક્લિકમાં ઓટો-ફિલ થાય છે!",
                hi="📍 Checkout पेज पर 'Home', 'Office', 'Work' एड्रेस प्रीसेट मिलते हैं जिनसे एक क्लिक में पता भर जाता है!",
                en="📍 On Checkout, pick quick saved-location presets (Home, Office, Work, Other) to auto-fill your Ahmedabad address in one tap!",
            )
            action = [{"label": "Go to Checkout", "url": "/checkout/"}]
            intent_name = "address_presets_help"
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup(reply, lang)
        result["intent"] = intent_name
        result["action_links"] = action
        log = _save_question_log(request, user_obj, raw_msg, lang, intent_name, result["reply"], False)
        result["log_id"] = log.id
        return result

    # 18. Contact / Store Address / Hours
    if _has_word(low, "contact", "number", "phone", "call", "whatsapp", "email", "address", "shop address", "timing", "hours", "open"):
        reply = _msg(
            lang,
            f"📞 Phone / WhatsApp: {STORE_FACTS['phone']}\n"
            f"📧 Email: {STORE_FACTS['email']}\n"
            f"📍 Address: {STORE_FACTS['hub_address']}\n"
            f"⏰ Timing: {STORE_FACTS['timing']}",
            gu=f"📞 ફોન / WhatsApp: {STORE_FACTS['phone']}\n"
            f"📧 ઈમેઈલ: {STORE_FACTS['email']}\n"
            f"📍 સરનામું: {STORE_FACTS['hub_address']}\n"
            f"⏰ સમય: {STORE_FACTS['timing']}",
            hi=f"📞 फ़ोन / WhatsApp: {STORE_FACTS['phone']}\n"
            f"📧 ईमेल: {STORE_FACTS['email']}\n"
            f"📍 पता: {STORE_FACTS['hub_address']}\n"
            f"⏰ समय: {STORE_FACTS['timing']}",
            en=f"📞 Phone / WhatsApp: {STORE_FACTS['phone']}\n"
            f"📧 Email: {STORE_FACTS['email']}\n"
            f"📍 Address: {STORE_FACTS['hub_address']}\n"
            f"⏰ Hours: {STORE_FACTS['timing']}",
        )
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup(reply, lang)
        result["intent"] = "contact"
        result["action_links"] = [{"label": "Contact & Map", "url": "/contact"}]
        log = _save_question_log(request, user_obj, raw_msg, lang, "contact", result["reply"], False)
        result["log_id"] = log.id
        return result

    # 18b. Capability / Help & Polite Thanks / Goodbye closings
    if _has_word(low, "help", "madad", "features", "options", "su puchhi saku", "what can you do", "kaise use"):
        reply = _msg(
            lang,
            "🤖 Hu tamne aa badhi babato ma madad kari saku:\n"
            "1) Gujarati / Hindi / English ma 500+ products na bhav, stock, 250g/500g/1kg packs ane fayda (e.g. 'gajar', 'bhindo', 'variyali')\n"
            "2) Season/Category picks (Winter, Summer, Organic, Exotic, Under ₹100)\n"
            "3) Ahmedabad Pincode delivery, Express 9-10 min ETA & Coupons\n"
            "4) Live Order Tracking, Cancel, Wallet, PDF Invoice & 24h Refund help!",
            gu="🤖 હું તમને આ બધી બાબતોમાં મદદ કરી શકું:\n"
            "1) ગુજરાતી/હિન્દી/અંગ્રેજીમાં ફળ-શાકભાજીના લાઈવ ભાવ, સ્ટોક, વજન અને ફાયદા\n"
            "2) શિયાળો/ઉનાળો/ઓર્ગેનિક/₹100 થી ઓછા ભાવની આઈટમ્સ\n"
            "3) ડિલિવરી પિનકોડ, કૂપન ઓફર, ઓર્ડર ટ્રેકિંગ અને 24 કલાક રિફંડ મદદ!",
            hi="🤖 मैं आपकी इन सभी चीज़ों में मदद कर सकता हूँ:\n"
            "1) हिंदी/गुजराती/अंग्रेज़ी में सभी फल-सब्ज़ी के लाइव दाम, स्टॉक, वज़न और फायदे\n"
            "2) सीज़नल, ऑर्गेनिक और ₹100 से कम वाले आइटम\n"
            "3) पिनकोड डिलीवरी, कूपन, ऑर्डर ट्रैकिंग और रिफंड सहायता!",
            en="🤖 Here's everything I can answer for you:\n"
            "1) Live prices, stock, 250g/500g/1kg packs & benefits in Gujarati, Hindi, or English (try 'gajar', 'bhindo', 'Dragon Fruit')\n"
            "2) Seasonal (Winter/Summer/Monsoon), Organic, Trending & Under ₹100 picks\n"
            "3) Pincode delivery check, Coupon codes, Order Tracking, Wallet & PDF Invoices!",
        )
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup(reply, lang)
        result["intent"] = "bot_help"
        result["quick_replies"] = ["gajar no bhav", "bhindo", "Under 100 picks", "Active coupons?"]
        log = _save_question_log(request, user_obj, raw_msg, lang, "bot_help", result["reply"], False)
        result["log_id"] = log.id
        return result

    if _has_word(low, "thank", "thanks", "thank you", "thnx", "dhanyawad", "aabhar", "shukriya", "bye", "goodbye", "avjo", "aavjo", "ok", "okay", "great", "awesome", "saras", "mast", "badiya", "badhiya"):
        reply = _msg(
            lang,
            "Aabhar! Tamaro divas saras rahe 🍏 Jyare pan fresh fruits/veggies joiye tyare yaad karjo!",
            gu="ખૂબ ખૂબ આભાર! તમારો દિવસ શુભ રહે 🍏 ફરી મળીશું!",
            hi="धन्यवाद! आपका दिन शुभ हो 🍏 ताज़े फलों के लिए फिर आइए!",
            en="You're very welcome! Have a fresh and wonderful day 🍏 Ask anytime!",
        )
        _set_bot_session(request, active_pref, lang)
        result["reply"] = reply
        result["intent"] = "thanks_closing"
        result["quick_replies"] = ["Aaje kayu fruit fresh 6e?", "Active coupons?"]
        log = _save_question_log(request, user_obj, raw_msg, lang, "thanks_closing", reply, False)
        result["log_id"] = log.id
        return result

    # 19. Match Custom Admin-added FAQs dynamically (`BotFAQ` table!)
    faqs = list(BotFAQ.objects.filter(is_active=True).order_by("sort_order", "id"))
    best_faq = None
    best_score = 0
    msg_words = set(re.findall(r"[a-z0-9\u0A80-\u0AFF\u0900-\u097F]{3,}", low))
    for faq in faqs:
        kws = {w.strip().lower() for w in (faq.keywords or "").split(",") if w.strip()}
        q_words = set(re.findall(r"[a-z0-9\u0A80-\u0AFF\u0900-\u097F]{3,}", f"{faq.question_gu} {faq.question_en}".lower()))
        score = len(msg_words & kws) * 3 + len(msg_words & q_words)
        if score > best_score:
            best_score = score
            best_faq = faq

    if best_faq and best_score >= 4:
        BotFAQ.objects.filter(id=best_faq.id).update(hit_count=F("hit_count") + 1)
        ans = best_faq.answer_en if (lang in ("en", "hi") and best_faq.answer_en) else best_faq.answer_gu
        _set_bot_session(request, active_pref, lang)
        result["reply"] = _add_followup(ans, lang)
        result["intent"] = f"faq_{best_faq.category}"
        log = _save_question_log(request, user_obj, raw_msg, lang, result["intent"], result["reply"], False)
        result["log_id"] = log.id
        return result

    # 19b. Live Catalog Description / Nutrition / Substring Rescue before generic fallback
    _RESCUE_STOP = {
        "price", "prices", "cost", "bhav", "today", "aaje", "kya", "hai", "hain", "kaise", "kitna",
        "kitne", "ketlo", "ketla", "what", "which", "where", "when", "from", "have", "does", "with",
        "this", "that", "your", "store", "shop", "tell", "about", "info", "details", "show", "give",
        "want", "need", "please", "thank", "thanks", "hello", "chale", "male", "malse", "thase",
        "karvo", "karvu", "karo", "karu", "kare", "nahi", "nahin", "nathi", "food", "foods", "item",
        "items", "product", "products", "fruit", "fruits", "veggie", "veggies", "thing", "things",
        "something", "anything", "good", "best", "help", "asdkjh", "ignore", "zzzz",
    }
    search_tokens = [
        t for t in re.findall(r"[a-z]{4,}", low)
        if t not in _RESCUE_STOP
    ]
    if search_tokens:
        q_filter = Q()
        for tok in search_tokens[:4]:
            q_filter |= (
                Q(products_name__icontains=tok)
                | Q(products_discription__icontains=tok)
                | Q(health_benefits__icontains=tok)
                | Q(category__name__icontains=tok)
            )
        rescue_hits = list(
            new_products.objects.select_related("category")
            .prefetch_related("variants")
            .filter(q_filter)
            .order_by("-stock_qty", "-is_bestseller", "id")[:3]
        )
        if rescue_hits:
            lines = []
            for p in rescue_hits:
                st = "✅" if p.is_in_stock else "Sold Out"
                lines.append(f"🍏 {p.products_name} ({p.category.name}): ₹{p.products_price}/kg • {st}")
            _set_bot_session(request, active_pref, lang)
            result["reply"] = _add_followup("\n".join(lines), lang)
            result["intent"] = "catalog_search"
            result["product_cards"] = [_serialize_product_card(p) for p in rescue_hits]
            result["action_links"] = [{"label": "Open Shop", "url": "/shop"}]
            log = _save_question_log(request, user_obj, raw_msg, lang, "catalog_search", result["reply"], False)
            result["log_id"] = log.id
            return result

    # 20. Optional Gemini API fallback (only if GEMINI_API_KEY configured); else honest Rule-1 fallback + log for FAQ expansion
    llm_reply = _optional_gemini_reply(raw_msg, lang, _build_live_snapshot_for_llm())
    if llm_reply:
        _set_bot_session(request, active_pref, lang)
        result["reply"] = llm_reply
        result["intent"] = "gemini_assisted"
        log = _save_question_log(request, user_obj, raw_msg, lang, "gemini_assisted", llm_reply, True)
        result["log_id"] = log.id
        return result

    fallback_reply = _msg(
        lang,
        f"Aa mate hu confirm nathi, please customer care ne sampark karo: {STORE_FACTS['phone']} / {STORE_FACTS['email']}. 🙏\n"
        f"Tame mane product price, delivery pincode, payment ke order tracking vishe pan puchhi sako 6o!",
        gu=f"આ બાબતે હું કન્ફર્મ નથી, કૃપા કરીને કસ્ટમર કેર પર સંપર્ક કરો: {STORE_FACTS['phone']} / {STORE_FACTS['email']}. 🙏\n"
        f"તમે મને ફળના ભાવ, ડિલિવરી પિનકોડ, પેમેન્ટ કે ઓર્ડર ટ્રેકિંગ વિશે પૂછી શકો છો!",
        hi=f"इस बारे में मुझे पक्की जानकारी नहीं है, कृपया कस्टमर केयर से संपर्क करें: {STORE_FACTS['phone']} / {STORE_FACTS['email']}. 🙏\n"
        f"आप मुझसे फलों के दाम, डिलीवरी पिनकोड, पेमेंट या ऑर्डर ट्रैकिंग के बारे में पूछ सकते हैं!",
        en=f"I'm not fully certain about that — please contact customer care at {STORE_FACTS['phone']} or {STORE_FACTS['email']}. 🙏\n"
        f"You can also ask me about live fruit prices, pincodes, coupons, or order tracking!",
    )
    _set_bot_session(request, active_pref, lang)
    result["reply"] = _add_followup(fallback_reply, lang)
    result["intent"] = "unanswered_fallback"
    result["quick_replies"] = [
        "Aaje kayu fruit fresh 6e?",
        "Delivery charge ketlo 6e?",
        "Contact number su 6e?",
    ]
    log = _save_question_log(request, user_obj, raw_msg, lang, "unanswered_fallback", result["reply"], True)
    result["log_id"] = log.id
    return result


def _finalize_complaint(request, user_obj, raw_msg, order_ref, uploaded_photo, lang):
    """Persist complaint context into ContactMessage so store support sees it alongside BotQuestionLog."""
    name = (user_obj.name if user_obj else "") or "Guest Customer (Fruity Bot)"
    email = (user_obj.email if user_obj else "") or "guest@fruitables.local"
    summary_parts = []
    if order_ref:
        summary_parts.append(f"Order #{order_ref}")
    if raw_msg:
        summary_parts.append(raw_msg[:500])
    if uploaded_photo:
        summary_parts.append("[Photo attached in Fruity Bot Log]")
    ContactMessage.objects.create(
        name=name[:120],
        email=email,
        message="Fruity Complaint Report: " + " | ".join(summary_parts or ["Damaged/Spoiled item inquiry"]),
    )
    ref_txt = f" (Order #{order_ref})" if order_ref else ""
    photo_txt_gujlish = " Photo pan save thayi gayo 6e! 📸" if uploaded_photo else ""
    return _msg(
        lang,
        f"✅ Tamara complaint{ref_txt} note kari lidhi chhe.{photo_txt_gujlish}\n"
        f"Amari Ahmedabad team 24 kalak ni andar tamara replace ke refund (Instant Wallet / 30-day Bank) mate sampark karse.\n"
        f"Quick madad: {STORE_FACTS['phone']} | {STORE_FACTS['email']}",
        gu=f"✅ તમારી ફરિયાદ{ref_txt} નોંધાઈ ગઈ છે.{' ફોટો પણ સેવ થઈ ગયો છે! 📸' if uploaded_photo else ''}\n"
        f"અમારી ટીમ 24 કલાકમાં રિપ્લેસમેન્ટ કે રિફંડ માટે તમારો સંપર્ક કરશે.\n"
        f"તાત્કાલિક મદદ: {STORE_FACTS['phone']} | {STORE_FACTS['email']}",
        hi=f"✅ आपकी शिकायत{ref_txt} दर्ज हो गई है।{' फोटो भी सेव हो गई है! 📸' if uploaded_photo else ''}\n"
        f"हमारी टीम 24 घंटे में रिप्लेसमेंट या रिफंड के लिए आपसे संपर्क करेगी। हेल्पलाइन: {STORE_FACTS['phone']}",
        en=f"✅ Your complaint{ref_txt} has been logged!{' Photo received.' if uploaded_photo else ''}\n"
        f"Our team handles replacements & refunds within 24 hours. Urgent help: {STORE_FACTS['phone']} | {STORE_FACTS['email']}",
    )


def _save_question_log(request, user_obj, raw_msg, lang, intent, reply, needs_review, order_ref="", photo=None, redacted=False):
    """Store sanitized question log cleanly for analytics & future FAQ creation."""
    sess_key = (request.session.session_key or "")[:40]
    safe_photo = None if (photo and getattr(settings, "IS_VERCEL", False)) else photo
    try:
        return BotQuestionLog.objects.create(
            user=user_obj,
            session_ref=sess_key,
            question_text=_sanitize_for_log(raw_msg, redacted=redacted),
            detected_lang=lang,
            intent=intent[:50],
            reply_preview=(reply or "")[:500],
            needs_review=needs_review,
            order_ref=order_ref[:30],
            complaint_photo=safe_photo,
        )
    except OSError:
        return BotQuestionLog.objects.create(
            user=user_obj,
            session_ref=sess_key,
            question_text=_sanitize_for_log(raw_msg, redacted=redacted),
            detected_lang=lang,
            intent=intent[:50],
            reply_preview=(reply or "")[:500],
            needs_review=needs_review,
            order_ref=order_ref[:30],
            complaint_photo=None,
        )
