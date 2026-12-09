"""Kinds of business. Each adds the income and cost categories that business actually has."""

# key, label, icon, group, extra income categories, extra cost categories
_T = [
    ("provision", "Provision or grocery store", "🛒", "Shops and trading", ["Drinks and snacks"], ["Packaging", "Shop security"]),
    ("supermarket", "Supermarket or mini-mart", "🏪", "Shops and trading", ["Bakery counter", "Other departments"], ["Packaging", "Shelving and displays"]),
    ("fashion_shop", "Fashion or boutique", "👗", "Shops and trading", ["Clothing sales", "Accessories sales"], ["Packaging", "Display and mannequins"]),
    ("electronics", "Phones and electronics", "📱", "Shops and trading", ["Device sales", "Accessories sales", "Repairs income"], ["Spare parts", "Packaging"]),
    ("pharmacy", "Pharmacy or chemist", "💊", "Shops and trading", ["Drug sales", "Consultation fees"], ["Licences and permits", "Cold chain and storage"]),
    ("building_materials", "Building materials", "🧱", "Shops and trading", ["Cement and blocks", "Roofing and iron"], ["Loading and offloading", "Warehouse rent"]),
    ("auto_parts", "Auto parts", "🚗", "Shops and trading", ["Parts sales", "Fitting charges"], ["Import and clearing", "Warehouse rent"]),
    ("beauty_shop", "Cosmetics and beauty products", "💄", "Shops and trading", ["Product sales"], ["Packaging", "Samples and testers"]),
    ("wholesale", "Wholesale or market trading", "🧺", "Shops and trading", ["Bulk sales", "Retail sales"], ["Market levies", "Loading and offloading", "Storage"]),
    ("online_store", "Online store", "📦", "Shops and trading", ["Online orders"], ["Delivery and dispatch", "Platform fees", "Packaging", "Ads and promotion"]),
    ("restaurant", "Restaurant or canteen", "🍲", "Food and drink", ["Dine-in sales", "Takeaway and delivery"], ["Ingredients", "Cooking gas", "Kitchen supplies"]),
    ("bakery", "Bakery", "🥖", "Food and drink", ["Bread and cakes", "Custom orders"], ["Flour and ingredients", "Cooking gas", "Packaging"]),
    ("bar", "Bar or lounge", "🍻", "Food and drink", ["Drinks sales", "Food sales", "Event bookings"], ["Drinks stock", "Entertainment and DJ", "Licences and permits"]),
    ("catering", "Catering or events food", "🍽️", "Food and drink", ["Catering jobs", "Event packages"], ["Ingredients", "Cooking gas", "Staff for events", "Equipment hire"]),
    ("street_food", "Street food or small vendor", "🥘", "Food and drink", ["Daily sales"], ["Ingredients", "Cooking gas"]),
    ("drinks_distribution", "Water or drinks distribution", "💧", "Food and drink", ["Distribution sales"], ["Stock purchases", "Vehicle running costs"]),
    ("meat_fish", "Fish, meat or frozen foods", "🐟", "Food and drink", ["Fish and meat sales"], ["Cold storage and power", "Ice", "Packaging"]),
    ("salon", "Salon or barbershop", "💇", "Services", ["Hair and styling", "Product sales"], ["Hair and beauty products", "Salon equipment"]),
    ("tailor", "Tailor or fashion designer", "🧵", "Services", ["Sewing jobs", "Fabric sales"], ["Fabric and materials", "Sewing supplies"]),
    ("laundry", "Laundry or dry cleaning", "🧺", "Services", ["Laundry jobs"], ["Detergents and chemicals", "Water and gas"]),
    ("mechanic", "Mechanic or auto workshop", "🔧", "Services", ["Repair jobs", "Parts sales"], ["Spare parts", "Workshop tools"]),
    ("cleaning", "Cleaning or facility services", "🧽", "Services", ["Cleaning contracts"], ["Cleaning supplies", "Staff for jobs", "Equipment"]),
    ("photography", "Photography or events", "📸", "Services", ["Shoots and events", "Print sales"], ["Equipment and repairs", "Editing software", "Assistants"]),
    ("printing", "Printing or business centre", "🖨️", "Services", ["Printing jobs", "Branding and design"], ["Paper and ink", "Machine repairs"]),
    ("technician", "Repairs or technician", "🛠️", "Services", ["Repair jobs", "Installation jobs"], ["Parts and materials", "Tools"]),
    ("consulting", "Consulting or freelance", "💼", "Services", ["Project fees", "Retainers"], ["Software and subscriptions", "Co-working and meetings"]),
    ("logistics", "Logistics or delivery", "🚚", "Services", ["Delivery income"], ["Vehicle repairs", "Fuel and diesel", "Tracking and insurance"]),
    ("transport", "Taxi, ride or transport", "🚕", "Services", ["Trip income"], ["Vehicle repairs", "Union and park dues", "Insurance"]),
    ("school", "School or tutoring", "🎓", "Education and health", ["School fees", "Lesson fees", "Registration fees"], ["Teaching materials", "Teachers' allowances"]),
    ("clinic", "Clinic or laboratory", "🏥", "Education and health", ["Consultations", "Tests and procedures", "Drug sales"], ["Medical supplies", "Licences and permits"]),
    ("gym", "Gym or fitness", "🏋️", "Education and health", ["Memberships", "Training sessions"], ["Equipment and repairs", "Trainers"]),
    ("daycare", "Daycare or crèche", "🧒", "Education and health", ["Childcare fees"], ["Food for children", "Play and learning materials"]),
    ("poultry", "Poultry farm", "🐔", "Farming", ["Egg sales", "Bird sales", "Manure sales"], ["Feed", "Vaccines and drugs", "Day-old chicks", "Farm labour"]),
    ("crop_farm", "Crop farm", "🌾", "Farming", ["Crop sales", "Produce sales"], ["Seeds and seedlings", "Fertiliser and chemicals", "Farm labour", "Farm tools"]),
    ("livestock", "Livestock or fish farm", "🐄", "Farming", ["Animal sales", "Fish sales"], ["Feed", "Vaccines and drugs", "Farm labour"]),
    ("agro_processing", "Agro-processing", "🏭", "Farming", ["Processed goods sales"], ["Raw materials", "Machine repairs", "Packaging"]),
    ("software", "Software or IT services", "💻", "Technology and creative", ["Project fees", "Subscriptions income"], ["Software and subscriptions", "Hosting and domains", "Freelancers"]),
    ("media", "Media or content creation", "🎬", "Technology and creative", ["Sponsorships", "Client work", "Ad income"], ["Equipment", "Software and subscriptions", "Freelancers"]),
    ("entertainment", "Music or entertainment", "🎵", "Technology and creative", ["Show fees", "Streaming income", "Merchandise"], ["Studio and equipment", "Crew and artists"]),
    ("real_estate", "Real estate or rentals", "🏠", "Property and construction", ["Rent received", "Agency fees"], ["Property repairs", "Property levies", "Caretaker"]),
    ("construction", "Construction or contracting", "👷", "Property and construction", ["Contract payments", "Variation orders"], ["Building materials", "Site labour", "Equipment hire"]),
    ("hotel", "Hotel or guest house", "🛏️", "Property and construction", ["Room income", "Food and bar sales"], ["Laundry and linen", "Room supplies", "Booking commissions"]),
    ("nonprofit", "Church, mosque or non-profit", "⛪", "Other", ["Offerings and donations", "Grants", "Event income"], ["Programmes and outreach", "Welfare"]),
    ("other", "Other business", "🧩", "Other", [], []),
]

TYPES = [{"key": k, "label": l, "icon": i, "group": g, "income": inc, "expense": exp} for k, l, i, g, inc, exp in _T]
BY_KEY = {t["key"]: t for t in TYPES}
LEGACY = {"retail": "provision", "food": "restaurant", "services": "consulting"}


def get(key: str) -> dict | None:
    return BY_KEY.get(LEGACY.get(key, key))


def public() -> list[dict]:
    return [{"key": t["key"], "label": t["label"], "icon": t["icon"], "group": t["group"], "income_n": len(t["income"]), "expense_n": len(t["expense"])} for t in TYPES]
