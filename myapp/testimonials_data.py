"""Deterministic generator of 450 unique, authentic Fruitables customer testimonials."""

FEATURED_FOUR = [
    {
        "customer_name": "Priya Mehta",
        "role_location": "Nutritionist, Ahmedabad",
        "quote": (
            "Fruitables delivers super fresh apples, berries, and leafy greens right on time every week. "
            "The quality feels just like picking straight from the farm!"
        ),
        "rating": 5,
        "product_tag": "Apples & Berries",
        "avatar_img": "img/testimonial-client-1.jpg",
    },
    {
        "customer_name": "Rohan Patel",
        "role_location": "Software Engineer, Ahmedabad",
        "quote": (
            "I love how easy it is to order seasonal fruits and organic vegetables here. Prices are fair, "
            "packaging is hygienic, and delivery is always reliable."
        ),
        "rating": 5,
        "product_tag": "Seasonal Produce",
        "avatar_img": "img/testimonial-client-2.jpg",
    },
    {
        "customer_name": "Neha Desai",
        "role_location": "Home Chef & Baker, Ahmedabad",
        "quote": (
            "As a home baker and mom, I rely on fresh avocados, figs, and mangoes. Fruitables never "
            "disappoints on sweetness or freshness!"
        ),
        "rating": 5,
        "product_tag": "Avocados, Figs & Mango",
        "avatar_img": "img/testimonial-client-3.jpg",
    },
    {
        "customer_name": "Vikram Shah",
        "role_location": "Fitness Coach, Ahmedabad",
        "quote": (
            "Quick checkout, transparent pricing, and great customer support. Ordering daily veggies "
            "for my family has never been this effortless."
        ),
        "rating": 4,
        "product_tag": "Daily Veggies",
        "avatar_img": "img/testimonial-client-4.jpg",
    },
]

_FIRST_NAMES = [
    "Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Sai", "Reyansh", "Ayaan", "Krishna", "Ishaan",
    "Diya", "Ananya", "Saanvi", "Aadhya", "Kiara", "Myra", "Pari", "Riya", "Kavya", "Meera",
    "Dhruv", "Kabir", "Rudra", "Atharv", "Pranav", "Shaurya", "Darsh", "Parth", "Harsh", "Kunal",
    "Nidhi", "Pooja", "Shruti", "Swati", "Sneha", "Tanvi", "Komal", "Bhavna", "Jigna", "Hetal",
    "Manan", "Karan", "Nikhil", "Siddharth", "Gaurav", "Yash", "Smit", "Hardik", "Keyur", "Chirag",
    "Foram", "Kruti", "Mansi", "Nirali", "Roshni", "Payal", "Sejal", "Urvashi", "Vasudha", "Zeel",
    "Suresh", "Mahesh", "Ramesh", "Dinesh", "Kamlesh", "Paresh", "Hitesh", "Jignesh", "Kalpesh", "Alpesh",
    "Anita", "Sunita", "Geeta", "Smita", "Rekha", "Alka", "falguni", "Minal", "Sheetal", "Dipika",
]

_LAST_NAMES = [
    "Patel", "Shah", "Mehta", "Desai", "Parekh", "Modi", "Trivedi", "Joshi", "Bhatt", "Pandya",
    "Prajapati", "Solanki", "Chauhan", "Rathod", "jadeja", "Kulkarni", "Jain", "Agarwal", "Verma", "Sharma",
    "Gupta", "kapoor", "Nair", "Iyer", "Menon", "Rao", "Reddy", "Kothari", "Sanghvi", "Vora",
    "Gohil", "Zala", "makwana", "Parmar", "Thakor", "Soni", "Panchal", "Mistry", "Kadia", "Thakkar",
    "Bhatia", "Malhotra", "Khanna", "Singhal", "Bansal", "Mittal", "Tiwari", "Pandey", "Mishra", "Dubey",
    "Doshi", "Nanavati", "Choksi", "Sheth", "Dalal", "Gandhi", "Kansara", "Purohit", "Raval", "Oza",
]

_ROLES_CITIES = [
    "Homemaker, Navrangpura", "Software Architect, SG Highway", "Yoga Instructor, Satellite",
    "Pediatrician, Prahladnagar", "Gym Trainer, Bopal", "Bakery Owner, Vastrapur",
    "Professor, Bodakdev", "CA & Tax Consultant, C.G Road", "Interior Designer, Thaltej",
    "College Student, Ambawadi", "Restaurant Chef, Ellisbridge", "Dietitian, Paldi",
    "Bank Manager, Maninagar", "Graphic Designer, Naranpura", "Pharmacist, Ghatlodia",
    "Startup Founder, Sindhu Bhavan Road", "School Principal, Chandkheda", "Dentist, Science City",
    "Fashion Stylist, Memnagar", "Food Blogger, Drive In Road", "Data Analyst, Gota",
    "Civil Engineer, Nikol", "Organic Lifestyle Coach, Gandhinagar", "Musician, Vasna",
    "Boutique Owner, Law Garden", "Marathon Runner, Riverfront", "Senior Consultant, Sabarmati",
    "Chartered Engineer, Motera", "Health Coach, South Bopal", "Tea Sommelier, Ashram Road",
]

_BASKET_HIGHLIGHTS = [
    ("Gir Kesar Mangoes & Pomegranates", "Gir Kesar mangoes and ruby pomegranates", "Summer & Festive Fruits"),
    ("Carrots, Ladyfinger & Spinach", "crisp winter carrots, tender ladyfinger, and clean spinach", "Daily Gujarati Sabzi"),
    ("Mung Bean Sprouts & Broccoli", "crunchy mung bean sprouts and pesticide-free broccoli florets", "Salad & Protein Greens"),
    ("Avocado, Dragon Fruit & Blueberry", "perfectly ripened avocados, vibrant dragon fruit, and blueberries", "Exotic Fruits Basket"),
    ("Cauliflower, Peas & Fresh Coriander", "tight snowy cauliflower, sweet green peas, and aromatic kothmir", "Family Kitchen Essentials"),
    ("Green Cardamom, Cumin & Variyali", "fragrant green cardamom, jeeru, and fennel seeds", "Whole Spices & Herbs"),
    ("Coconut, Mint & Sweet Lime", "chilled coconuts, fresh fudino, and juicy mosambi", "Morning Detox & Juices"),
    ("Button & Shiitake Mushrooms", "spotless button mushrooms and earthy shiitake mushrooms", "Gourmet Mushrooms"),
    ("Organic Dates, Walnuts & Almonds", "soft Khajoor dates, Kashmiri walnuts, and Californian almonds", "Dry Fruits & Energy Mix"),
    ("Cantaloupe, Watermelon & Chiku", "honey-sweet cantaloupe, juicy watermelon, and ripe chiku", "Refreshing Hydration Picks"),
    ("Turmeric Root, Ginger & Tulsi", "fresh haldi root, zesty adu ginger, and aromatic tulsi leaves", "Immunity & Herbal Basket"),
    ("Beetroot, Sweet Potato & Turnip", "earthy beets, sweet shakkariya, and crisp winter turnips", "Root Vegetables"),
    ("Red Onion, Tomato & Potato", "firm red onions, vine-ripened tomatoes, and spotless potatoes", "Weekly Cooking Staples"),
    ("Oats, Quinoa, Ragi & Chia Seeds", "rolled oats, protein-rich quinoa, finger millet, and chia seeds", "Healthy Grains & Millets"),
    ("Organic Jaggery, Ghee & Raw Honey", "pure organic gol jaggery, cow ghee, and wild forest honey", "Organic Pantry"),
    ("Strawberry, Litchi & Kiwi", "sweet red strawberries, juicy litchis, and tangy kiwis", "Kid-Friendly Fruit Box"),
]

_OPENERS = [
    "Every order of {items} arrives cold-washed, sorted by hand, and bursting with natural aroma.",
    "Switched our entire household grocery run to Fruitables after trying their {items}.",
    "Honestly impressed by how fresh the {items} stay in the fridge even five days after delivery.",
    "Ordered {items} for a Sunday family lunch and every single piece was firm, spotless, and naturally sweet.",
    "Finding trustworthy {items} in Ahmedabad used to take three market stops—now one quick order covers everything.",
    "Love the consistent grading on {items}; zero bruised pieces and exact 250g/500g/1kg pack weights.",
    "The morning slot brought {items} straight to our door in crisp, moisture-safe crates.",
    "My kids actually look forward to fruit bowls now because their {items} taste genuinely farm-fresh.",
    "Even during peak summer heat, Fruitables delivered chilled {items} within minutes of checkout.",
    "Using Fruity Bot in Gujarati made picking {items} super simple for my parents too!",
]

_CLOSERS = [
    "Instant Express from C.G Road plus one-tap Home address presets save me at least an hour every week.",
    "The tiered cart coupons and Night Mode browsing make late-evening restocking effortless.",
    "UPI, Card, and COD under ₹500 work seamlessly, and PDF invoice download is super convenient.",
    "Clean packaging, zero hidden charges, and transparent pricing every single time.",
    "Ordered for over six months now—consistently fresh, fair prices, and polite delivery partners.",
    "Free delivery above ₹500 and live 4-stage tracking take all the guesswork out of online grocery shopping.",
    "Even my dietitian clients ask where I source such vibrant greens and seasonal berries!",
    "Plus the Gujarati support on Fruity Assistant helps my grandmother check prices in seconds.",
    "Fruitables Wallet cashback and single-tap +/- cart steppers make repeat orders a breeze.",
    "Hands down the freshest farm-to-kitchen experience across Ahmedabad right now.",
]


def build_450_testimonials():
    """Return 450 deterministic, non-duplicating testimonials (4 featured + 446 unique customers)."""
    records = []
    used_names = set()

    for idx, item in enumerate(FEATURED_FOUR, start=1):
        used_names.add(item["customer_name"].lower())
        records.append(
            {
                "customer_name": item["customer_name"],
                "role_location": item["role_location"],
                "quote": item["quote"],
                "rating": item["rating"],
                "product_tag": item["product_tag"],
                "avatar_img": item["avatar_img"],
                "sort_order": idx,
                "is_featured": True,
                "is_active": True,
            }
        )

    fn_count = len(_FIRST_NAMES)
    ln_count = len(_LAST_NAMES)
    generated = 0
    cursor = 0
    while generated < 446:
        fn = _FIRST_NAMES[cursor % fn_count].capitalize()
        ln = _LAST_NAMES[((cursor // fn_count) + (cursor * 7)) % ln_count].capitalize()
        full_name = f"{fn} {ln}"
        cursor += 1
        if full_name.lower() in used_names:
            continue
        used_names.add(full_name.lower())

        i = generated
        generated += 1
        role_city = _ROLES_CITIES[(i * 3 + i // 10) % len(_ROLES_CITIES)]
        items_phrase, tag_label = None, None
        basket_tpl = _BASKET_HIGHLIGHTS[i % len(_BASKET_HIGHLIGHTS)]
        tag_label, items_phrase, cat_context = basket_tpl

        opener = _OPENERS[(i * 5 + i // len(_BASKET_HIGHLIGHTS)) % len(_OPENERS)].format(items=items_phrase)
        closer = _CLOSERS[(i * 3 + i // 7) % len(_CLOSERS)]
        quote = f"{opener} ({cat_context}) {closer}"

        rating = 4 if (i % 9 == 4) else 5
        # Keep top 30 marked is_featured so Owl Carousel smoothly showcases diverse reviews without DOM bloat
        is_feat = generated <= 26

        records.append(
            {
                "customer_name": full_name,
                "role_location": role_city,
                "quote": quote,
                "rating": rating,
                "product_tag": tag_label,
                "avatar_img": "",
                "sort_order": 4 + generated,
                "is_featured": is_feat,
                "is_active": True,
            }
        )

    return records
