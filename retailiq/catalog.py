"""Made-up stores and products. Not based on any real retailer."""

# number, city, how busy, usual hours to refill a shelf, daily unrecorded loss per unit
# on the shelf, and how its till writes timestamps
STORES = [
    (1, "Tempe", 1.25, 2.5, 0.0020, "local"),
    (2, "Mesa", 1.05, 4.0, 0.0030, "local"),
    (3, "Chandler", 1.00, 3.0, 0.0020, "local"),
    (4, "Gilbert", 0.90, 2.0, 0.0015, "local"),
    (5, "Scottsdale", 1.10, 3.0, 0.0020, "utc"),
    (6, "Glendale", 0.95, 7.5, 0.0060, "local"),
    (7, "Peoria", 0.80, 5.0, 0.0030, "us_format"),
    (8, "Tucson", 1.15, 6.0, 0.0080, "local"),
    (9, "Flagstaff", 0.70, 3.5, 0.0025, "local"),
    (10, "Yuma", 0.75, 9.0, 0.0050, "local"),
]

# category: (days from supplier order to delivery, average daily units per product, products)
CATEGORIES = {
    "Dairy": (2, 5.0, [
        ("Whole Milk 1 gal", 3.79), ("2% Milk 1 gal", 3.79), ("Oat Milk 64 oz", 4.49),
        ("Large Eggs 12 ct", 3.99), ("Salted Butter 1 lb", 5.29), ("Greek Yogurt 32 oz", 5.99),
        ("Cheddar Block 8 oz", 3.49), ("Shredded Mozzarella 8 oz", 3.29), ("Sour Cream 16 oz", 2.49),
        ("Cream Cheese 8 oz", 2.99), ("Half and Half 16 oz", 2.79), ("Cottage Cheese 16 oz", 3.19)]),
    "Bakery": (1, 4.0, [
        ("White Bread Loaf", 2.49), ("Whole Wheat Loaf", 3.29), ("Sourdough Loaf", 4.99),
        ("Plain Bagels 6 ct", 3.79), ("Flour Tortillas 10 ct", 2.99), ("Corn Tortillas 30 ct", 2.79),
        ("Hamburger Buns 8 ct", 2.69), ("Hot Dog Buns 8 ct", 2.69), ("English Muffins 6 ct", 3.49),
        ("Blueberry Muffins 4 ct", 4.99), ("Croissants 6 ct", 5.49), ("Dinner Rolls 12 ct", 3.99)]),
    "Beverages": (4, 4.5, [
        ("Cola 12 pk", 7.49), ("Diet Cola 12 pk", 7.49), ("Sparkling Water 8 pk", 4.99),
        ("Bottled Water 24 pk", 4.49), ("Orange Juice 52 oz", 4.29), ("Apple Juice 64 oz", 3.49),
        ("Iced Tea 6 pk", 5.99), ("Sports Drink 8 pk", 7.99), ("Energy Drink 4 pk", 8.49),
        ("Cold Brew 32 oz", 5.49), ("Lemonade 52 oz", 3.29), ("Coconut Water 1 L", 4.19)]),
    "Snacks": (4, 3.5, [
        ("Potato Chips 8 oz", 4.29), ("Tortilla Chips 11 oz", 4.49), ("Pretzels 16 oz", 3.49),
        ("Popcorn 6 ct", 4.99), ("Trail Mix 14 oz", 6.99), ("Salted Peanuts 16 oz", 3.99),
        ("Granola Bars 6 ct", 3.79), ("Fruit Snacks 10 ct", 3.29), ("Crackers 13 oz", 3.99),
        ("Beef Jerky 3 oz", 6.49), ("Chocolate Bar 3 oz", 2.49), ("Sandwich Cookies 14 oz", 4.79)]),
    "Pantry": (5, 2.5, [
        ("Spaghetti 16 oz", 1.79), ("Marinara Sauce 24 oz", 3.49), ("Long Grain Rice 5 lb", 6.49),
        ("Black Beans 15 oz", 1.19), ("Diced Tomatoes 14 oz", 1.29), ("Olive Oil 17 oz", 9.99),
        ("Peanut Butter 16 oz", 3.49), ("Strawberry Jam 18 oz", 3.99), ("All Purpose Flour 5 lb", 3.99),
        ("Granulated Sugar 4 lb", 3.69), ("Oat Cereal 18 oz", 4.99), ("Chicken Broth 32 oz", 2.49)]),
    "Frozen": (4, 2.5, [
        ("Pepperoni Pizza", 6.99), ("Cheese Pizza", 6.49), ("Vanilla Ice Cream 48 oz", 5.49),
        ("Frozen Broccoli 12 oz", 2.29), ("Frozen Peas 12 oz", 1.99), ("Chicken Nuggets 32 oz", 8.99),
        ("French Fries 32 oz", 4.29), ("Waffles 10 ct", 3.49), ("Mixed Berries 16 oz", 5.99),
        ("Fish Sticks 24 oz", 7.49), ("Burritos 8 ct", 7.99), ("Fruit Bars 6 ct", 4.49)]),
    "Household": (6, 1.8, [
        ("Paper Towels 6 pk", 11.99), ("Toilet Paper 12 pk", 12.99), ("Laundry Detergent 92 oz", 12.49),
        ("Dish Soap 24 oz", 3.49), ("Trash Bags 40 ct", 9.99), ("All Purpose Cleaner 32 oz", 3.99),
        ("Sponges 6 ct", 4.49), ("Aluminum Foil 75 ft", 4.99), ("Sandwich Bags 100 ct", 3.99),
        ("Dishwasher Pods 32 ct", 10.99), ("Facial Tissue 4 pk", 6.49), ("Light Bulbs 4 pk", 8.99)]),
    "Personal Care": (6, 1.5, [
        ("Shampoo 12 oz", 5.99), ("Conditioner 12 oz", 5.99), ("Body Wash 18 oz", 6.49),
        ("Toothpaste 6 oz", 3.99), ("Toothbrush 2 ct", 4.99), ("Deodorant 2.6 oz", 5.49),
        ("Hand Soap 11 oz", 2.99), ("Sunscreen 8 oz", 9.99), ("Lip Balm 3 ct", 3.99),
        ("Cotton Swabs 500 ct", 3.79), ("Razors 4 ct", 8.99), ("Bandages 100 ct", 4.49)]),
}
