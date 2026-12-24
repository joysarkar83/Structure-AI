MATERIAL_SPECS = {
    "RCC": {
        "description": "Reinforced Cement Concrete (M25)",
        "compressive_strength_mpa": 25,
        "cost_per_sqm": 2800,
        "fire_rating": "4hr",
        "sound_insulation": "high",
        "sustainability": "medium",
    },
    "Precast Concrete": {
        "description": "Precast Concrete Panel",
        "compressive_strength_mpa": 40,
        "cost_per_sqm": 2200,
        "fire_rating": "4hr",
        "sound_insulation": "high",
        "sustainability": "medium",
    },
    "Steel Frame": {
        "description": "Structural Steel Frame",
        "compressive_strength_mpa": 250,
        "cost_per_sqm": 3500,
        "fire_rating": "1hr",
        "sound_insulation": "low",
        "sustainability": "medium",
    },
    "Mivan Aluminium Formwork": {
        "description": "Monolithic RCC with Aluminium Formwork (M30)",
        "compressive_strength_mpa": 30,
        "cost_per_sqm": 2600,
        "fire_rating": "4hr",
        "sound_insulation": "high",
        "sustainability": "medium",
    },
    "Hollow Concrete Block": {
        "description": "Load-Bearing Hollow Concrete Masonry Unit",
        "compressive_strength_mpa": 10,
        "cost_per_sqm": 1150,
        "fire_rating": "3hr",
        "sound_insulation": "high",
        "sustainability": "medium",
    },
    "CSEB (Earth Block)": {
        "description": "Compressed Stabilized Earth Block",
        "compressive_strength_mpa": 6,
        "cost_per_sqm": 900,
        "fire_rating": "3hr",
        "sound_insulation": "high",
        "sustainability": "very high",
    },
    "AAC Block": {
        "description": "Autoclaved Aerated Concrete Block",
        "compressive_strength_mpa": 4,
        "cost_per_sqm": 750,
        "fire_rating": "4hr",
        "sound_insulation": "high",
        "sustainability": "high",
    },
    "Fly Ash Brick": {
        "description": "Fly Ash Brick Masonry",
        "compressive_strength_mpa": 7.5,
        "cost_per_sqm": 850,
        "fire_rating": "2hr",
        "sound_insulation": "medium",
        "sustainability": "high",
    },
    "Red Brick": {
        "description": "Traditional Red Clay Brick",
        "compressive_strength_mpa": 5,
        "cost_per_sqm": 950,
        "fire_rating": "2hr",
        "sound_insulation": "medium",
        "sustainability": "low",
    },
    "CLC Block": {
        "description": "Cellular Lightweight Concrete Block",
        "compressive_strength_mpa": 3.5,
        "cost_per_sqm": 720,
        "fire_rating": "4hr",
        "sound_insulation": "high",
        "sustainability": "high",
    },
    "Porotherm Clay Block": {
        "description": "Perforated Thermal Clay Block",
        "compressive_strength_mpa": 5,
        "cost_per_sqm": 1100,
        "fire_rating": "4hr",
        "sound_insulation": "high",
        "sustainability": "high",
    },
    "Gypsum Drywall": {
        "description": "Metal-Stud Gypsum Drywall Partition",
        "compressive_strength_mpa": 1.5,
        "cost_per_sqm": 980,
        "fire_rating": "2hr",
        "sound_insulation": "medium",
        "sustainability": "medium",
    },
    "Calcium Silicate Board": {
        "description": "Moisture-Resistant Calcium Silicate Partition",
        "compressive_strength_mpa": 2.5,
        "cost_per_sqm": 1250,
        "fire_rating": "2hr",
        "sound_insulation": "medium",
        "sustainability": "medium",
    },
    "Toughened Glass Partition": {
        "description": "12mm Acoustic Toughened Glass Partition",
        "compressive_strength_mpa": 50,
        "cost_per_sqm": 2400,
        "fire_rating": "1hr",
        "sound_insulation": "medium",
        "sustainability": "medium",
    },
}


def recommend_materials(load_bearing, partitions):
    """
    Recommend primary + alternative construction materials from MATERIAL_SPECS
    based on structural score and wall span.
    """
    recommendations = []

    for wall in load_bearing:
        score = wall.get("structural_score", 60)
        length = wall.get("length", 100)
        length_m = length * 0.025

        if score >= 80 or length_m > 6.0:
            primary = "RCC"
            alternatives = ["Mivan Aluminium Formwork", "Steel Frame", "Precast Concrete"]
            reason = f"High-load structural wall (score: {score}/100). RCC provides superior strength and durability."
        elif score >= 60:
            primary = "Precast Concrete"
            alternatives = ["RCC", "Hollow Concrete Block", "Mivan Aluminium Formwork"]
            reason = f"Medium-load structural wall (score: {score}/100). Precast offers high strength with rapid assembly."
        else:
            primary = "Hollow Concrete Block"
            alternatives = ["RCC", "CSEB (Earth Block)", "Fly Ash Brick"]
            reason = f"Moderate load-bearing wall (score: {score}/100). Hollow concrete masonry balances strength and cost."

        recommendations.append({
            "wall_type": "load_bearing",
            "start": [int(wall["start"][0]), int(wall["start"][1])],
            "end": [int(wall["end"][0]), int(wall["end"][1])],
            "structural_score": score,
            "primary_material": primary,
            "alternatives": alternatives,
            "specs": MATERIAL_SPECS[primary],
            "reason": reason,
            "is_exterior": score >= 75,
        })

    for wall in partitions:
        length = wall.get("length", 100)
        length_m = length * 0.025

        if length_m > 5.0:
            primary = "Fly Ash Brick"
            alternatives = ["Porotherm Clay Block", "AAC Block", "Red Brick"]
            reason = "Long partition wall. Fly Ash Brick provides high flexural stability and eco-efficiency."
        elif length_m > 2.5:
            primary = "AAC Block"
            alternatives = ["CLC Block", "Porotherm Clay Block", "Fly Ash Brick"]
            reason = "Interior partition wall. AAC Block reduces dead load with strong thermal/acoustic insulation."
        else:
            primary = "Gypsum Drywall"
            alternatives = ["Calcium Silicate Board", "AAC Block", "Toughened Glass Partition"]
            reason = "Short interior partition. Drywall enables fast, lightweight, modular installation."

        recommendations.append({
            "wall_type": "partition",
            "start": [int(wall["start"][0]), int(wall["start"][1])],
            "end": [int(wall["end"][0]), int(wall["end"][1])],
            "structural_score": wall.get("structural_score", 30),
            "primary_material": primary,
            "alternatives": alternatives,
            "specs": MATERIAL_SPECS[primary],
            "reason": reason,
            "is_exterior": False,
        })

    return recommendations
