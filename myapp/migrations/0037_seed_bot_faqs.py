from django.db import migrations


DEFAULT_BOT_FAQS = [
    {
        "category": "delivery",
        "sort_order": 10,
        "question_gu": "Delivery charge ketlo 6e? Free delivery kyare male?",
        "question_en": "What is the delivery charge? When is delivery free?",
        "answer_gu": "₹500 thi ochha order par ₹50 delivery charge 6e. ₹500 ke tethi vadhu na order par delivery bilkul FREE 6e! 🚚 Express delivery Ahmedabad ma 9-10 mins (ane Scheduled slots 7 AM - 8 PM) ma male 6e.",
        "answer_en": "Delivery costs ₹50 on orders below ₹500, and is 100% FREE on orders of ₹500 or more! 🚚 Express delivery reaches across Ahmedabad in ~9-10 mins (or via Morning/Afternoon/Evening slots).",
        "keywords": "delivery charge,shipping,free delivery,50,500,ketlo,same day,fast",
    },
    {
        "category": "payment",
        "sort_order": 20,
        "question_gu": "Cash on Delivery (COD) ke UPI/Card chale?",
        "question_en": "Are Cash on Delivery (COD) and UPI/Cards accepted?",
        "answer_gu": "Ha! Razorpay dwara UPI, Credit/Debit Card, NetBanking ane Fruitables Wallet badhu chale 6e. Cash on Delivery (COD) ₹500 sudhi na Ahmedabad orders par available 6e. 💳",
        "answer_en": "Yes! Online Payment (UPI, Cards, NetBanking via Razorpay) and Fruitables Wallet work on all orders. Cash on Delivery (COD) is available on orders up to ₹500. 💳",
        "keywords": "cod,cash on delivery,upi,card,netbanking,razorpay,payment,wallet",
    },
    {
        "category": "refund",
        "sort_order": 30,
        "question_gu": "Fruit kharab ke sadel nikle to replace ke refund kyare male?",
        "question_en": "What if fruits/veggies arrive damaged or spoiled?",
        "answer_gu": "Maaf karjo! 24 kalak ma Order ID ane photo saathe contact (+91 6355971775 / Fruity chat) par moklo. Eligible refunds 100% Instant Fruitables Wallet ma turant ke original Bank/UPI par 30 divas ma aavi jay 6e. 🙏",
        "answer_en": "We sincerely apologize for any bad item! Share your Order ID + photo within 24 hours via Fruity chat or +91 6355971775. Eligible refunds are credited 100% instantly to your Fruitables Wallet or within 30 days to Bank/UPI.",
        "keywords": "kharab,sadel,rotten,damaged,spoil,replace,refund,complaint,bad fruit",
    },
    {
        "category": "tracking",
        "sort_order": 40,
        "question_gu": "Order cancel ke address change kevi rite karvo?",
        "question_en": "How do I cancel an order or edit delivery address?",
        "answer_gu": "Delivery pela Profile -> 'My Orders' ke 'Refunds' page par jai Cancel button dabavi sakay 6e. Address change dispatch ('Out for Delivery') pela Track Order page par thi thay 6e, ke +91 6355971775 par call karo. 📦",
        "answer_en": "You can cancel an active order anytime before delivery from Profile -> 'My Orders' or the Refunds page. Delivery address can be edited on the live Track Order page before 'Out for Delivery'. 📦",
        "keywords": "cancel order,address change,edit address,dispatch,track order",
    },
    {
        "category": "guide",
        "sort_order": 50,
        "question_gu": "Kela ane aam ne kevi rite store karvu? Pakelu fruit kevi rite olkhvu?",
        "question_en": "How should I store mangoes/bananas & check ripeness?",
        "answer_gu": "Kela ane aam ne pakva sudhi room temperature par rakho ane bija fruits thi alag rakho jethi jaldi pakai na jay. Pakelu fruit halka haath thi soft lage, mithi sughandh aave ane sundar golden-deep rang hoy! Pakya pachhi aam fridge ma 3-4 divas rahe 6e. 🥭🍌",
        "answer_en": "Keep bananas and mangoes at room temperature away from other fruits until ripe; once mangoes ripen, refrigerate for 3-4 days. Ripe fruit gives slightly to gentle pressure and smells sweet and fragrant. 🥭🍌",
        "keywords": "store,storage,kela,aam,mango,banana,pakelu,ripe,ripeness,fridge",
    },
    {
        "category": "order",
        "sort_order": 60,
        "question_gu": "Order kevi rite karvo? Account ke minimum order ketlo 6e?",
        "question_en": "How do I place an order? Is an account or minimum order needed?",
        "answer_gu": "1) Login/Register karo -> 2) Fruit ke veggie choose kari weight (250g/500g/1kg) select karo -> 3) Add to Cart dabavo -> 4) Cart ma Coupon check kari Checkout jao -> 5) Address + Pincode nakhine Online/COD thi confirm karo! Koi minimum order limit nathi (mahatam 25 units/item). 🛒",
        "answer_en": "1) Sign in/Register -> 2) Pick produce & weight (250g/500g/1kg) -> 3) Add to Cart -> 4) Apply coupon (if available) & go to Checkout -> 5) Enter Address + Pincode -> 6) Pay via Razorpay/Wallet or COD (<=₹500). No strict minimum order (max 25 units/item). 🛒",
        "keywords": "how to order,order kevi rite,account,minimum order,cart,add,remove,max 25",
    },
    {
        "category": "delivery",
        "sort_order": 70,
        "question_gu": "Maru pincode / Ahmedabad ma delivery kyare pahonchse?",
        "question_en": "Do you deliver to my pincode and how fast?",
        "answer_gu": "Fruitables ahmedabad hub (Samudra Complex, C.G Road) thi 380xxx Ahmedabad areas ma ~9-10 mins Instant Express ane same-day scheduled slots (Morning 7-10 AM, Afternoon 12-3 PM, Evening 5-8 PM) deliver kare 6e. 📍",
        "answer_en": "Fruitables delivers across Ahmedabad (380xxx pincodes from our C.G Road hub) in ~9-10 mins via Instant Express or scheduled Morning/Afternoon/Evening slots (7 AM - 8 PM). 📍",
        "keywords": "pincode,area,ahmedabad,380009,380,slot,timing,pahonchse,deliver",
    },
    {
        "category": "payment",
        "sort_order": 80,
        "question_gu": "Payment fail thay ane paisa kapai jay to su karvu?",
        "question_en": "What if my payment failed but money got deducted?",
        "answer_gu": "Chinta na karsho! Incomplete/failed transaction bank dwara automatically reverse thay 6e athva Refunds policy pramane verify kari Instant Wallet / 30 divas ma bank refund aapie 6e. Order ID saathe +91 6355971775 ke meetpidhadiya008@gmail.com par sampark karo. 💚",
        "answer_en": "Don't worry! Failed online holds auto-reverse via your bank/Razorpay, or we process verified cancellations via Instant Wallet / 30-day Bank refund. Share your Order ID at +91 6355971775 or meetpidhadiya008@gmail.com. 💚",
        "keywords": "payment failed,deducted,kapai jay,paisa,razorpay error,pending payment",
    },
    {
        "category": "offers",
        "sort_order": 90,
        "question_gu": "Bulk order (hotel/restaurant/function) ane live offers male 6e?",
        "question_en": "Do you take bulk/event orders and offer discounts?",
        "answer_gu": "Website par 1 item max 25 units order kari sakay 6e ane ₹500+ par Free Delivery male 6e. Hotel, restaurant ke wedding bulk orders ane active discount offers mate +91 6355971775 ke meetpidhadiya008@gmail.com par sampark karo! 🎉",
        "answer_en": "Online orders allow up to 25 units per item, and orders ₹500+ unlock FREE delivery. Active coupons (when enabled) show inside Cart, and for bulk hotel/event orders please reach +91 6355971775 or meetpidhadiya008@gmail.com! 🎉",
        "keywords": "bulk,wholesale,hotel,restaurant,wedding,function,offer,coupon,discount",
    },
    {
        "category": "contact",
        "sort_order": 100,
        "question_gu": "Customer care number, shop address ane timing su 6e?",
        "question_en": "What is customer care number, store address, and timing?",
        "answer_gu": "📞 Phone / WhatsApp: +91 6355971775\n📧 Email: meetpidhadiya008@gmail.com\n📍 Address: Code Vibe Innovation, Samudra Complex, C.G Road, Ahmedabad\n⏰ Delivery Slots: Daily 7:00 AM - 8:00 PM (Instant Express in 9-10 mins). 🌿",
        "answer_en": "📞 Phone / WhatsApp: +91 6355971775\n📧 Email: meetpidhadiya008@gmail.com\n📍 Address: Code Vibe Innovation, Samudra Complex, C.G Road, Ahmedabad\n⏰ Delivery Slots: Daily 7:00 AM - 8:00 PM (Instant Express ~9-10 mins). 🌿",
        "keywords": "contact,number,phone,whatsapp,email,address,timing,hours,store,shop",
    },
]


def seed_bot_faqs(apps, schema_editor):
    BotFAQ = apps.get_model("myapp", "BotFAQ")
    for item in DEFAULT_BOT_FAQS:
        BotFAQ.objects.get_or_create(
            question_gu=item["question_gu"],
            defaults=item,
        )


def unseed_bot_faqs(apps, schema_editor):
    BotFAQ = apps.get_model("myapp", "BotFAQ")
    questions = [item["question_gu"] for item in DEFAULT_BOT_FAQS]
    BotFAQ.objects.filter(question_gu__in=questions).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("myapp", "0036_botfaq_botquestionlog"),
    ]

    operations = [
        migrations.RunPython(seed_bot_faqs, unseed_bot_faqs),
    ]
