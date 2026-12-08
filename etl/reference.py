"""Static reference data: INE codes for Spain's regions and provinces.

Codes and official names follow the INE classification "Relación de
provincias por comunidades autónomas y sus códigos". Official names keep the
INE word order ("Coruña, A"); display names use the natural order ("A Coruña")
for dashboards and reports.
"""

# region_code -> (official INE name, display name)
REGIONS: dict[str, tuple[str, str]] = {
    "01": ("Andalucía", "Andalucía"),
    "02": ("Aragón", "Aragón"),
    "03": ("Asturias, Principado de", "Principado de Asturias"),
    "04": ("Balears, Illes", "Illes Balears"),
    "05": ("Canarias", "Canarias"),
    "06": ("Cantabria", "Cantabria"),
    "07": ("Castilla y León", "Castilla y León"),
    "08": ("Castilla - La Mancha", "Castilla-La Mancha"),
    "09": ("Cataluña", "Cataluña"),
    "10": ("Comunitat Valenciana", "Comunitat Valenciana"),
    "11": ("Extremadura", "Extremadura"),
    "12": ("Galicia", "Galicia"),
    "13": ("Madrid, Comunidad de", "Comunidad de Madrid"),
    "14": ("Murcia, Región de", "Región de Murcia"),
    "15": ("Navarra, Comunidad Foral de", "Comunidad Foral de Navarra"),
    "16": ("País Vasco", "País Vasco"),
    "17": ("Rioja, La", "La Rioja"),
    "18": ("Ceuta", "Ceuta"),
    "19": ("Melilla", "Melilla"),
}

# province_code -> (official INE name, display name, region_code)
PROVINCES: dict[str, tuple[str, str, str]] = {
    "01": ("Araba/Álava", "Araba/Álava", "16"),
    "02": ("Albacete", "Albacete", "08"),
    "03": ("Alicante/Alacant", "Alicante/Alacant", "10"),
    "04": ("Almería", "Almería", "01"),
    "05": ("Ávila", "Ávila", "07"),
    "06": ("Badajoz", "Badajoz", "11"),
    "07": ("Balears, Illes", "Illes Balears", "04"),
    "08": ("Barcelona", "Barcelona", "09"),
    "09": ("Burgos", "Burgos", "07"),
    "10": ("Cáceres", "Cáceres", "11"),
    "11": ("Cádiz", "Cádiz", "01"),
    "12": ("Castellón/Castelló", "Castellón/Castelló", "10"),
    "13": ("Ciudad Real", "Ciudad Real", "08"),
    "14": ("Córdoba", "Córdoba", "01"),
    "15": ("Coruña, A", "A Coruña", "12"),
    "16": ("Cuenca", "Cuenca", "08"),
    "17": ("Girona", "Girona", "09"),
    "18": ("Granada", "Granada", "01"),
    "19": ("Guadalajara", "Guadalajara", "08"),
    "20": ("Gipuzkoa", "Gipuzkoa", "16"),
    "21": ("Huelva", "Huelva", "01"),
    "22": ("Huesca", "Huesca", "02"),
    "23": ("Jaén", "Jaén", "01"),
    "24": ("León", "León", "07"),
    "25": ("Lleida", "Lleida", "09"),
    "26": ("Rioja, La", "La Rioja", "17"),
    "27": ("Lugo", "Lugo", "12"),
    "28": ("Madrid", "Madrid", "13"),
    "29": ("Málaga", "Málaga", "01"),
    "30": ("Murcia", "Murcia", "14"),
    "31": ("Navarra", "Navarra", "15"),
    "32": ("Ourense", "Ourense", "12"),
    "33": ("Asturias", "Asturias", "03"),
    "34": ("Palencia", "Palencia", "07"),
    "35": ("Palmas, Las", "Las Palmas", "05"),
    "36": ("Pontevedra", "Pontevedra", "12"),
    "37": ("Salamanca", "Salamanca", "07"),
    "38": ("Santa Cruz de Tenerife", "Santa Cruz de Tenerife", "05"),
    "39": ("Cantabria", "Cantabria", "06"),
    "40": ("Segovia", "Segovia", "07"),
    "41": ("Sevilla", "Sevilla", "01"),
    "42": ("Soria", "Soria", "07"),
    "43": ("Tarragona", "Tarragona", "09"),
    "44": ("Teruel", "Teruel", "02"),
    "45": ("Toledo", "Toledo", "08"),
    "46": ("Valencia/València", "Valencia/València", "10"),
    "47": ("Valladolid", "Valladolid", "07"),
    "48": ("Bizkaia", "Bizkaia", "16"),
    "49": ("Zamora", "Zamora", "07"),
    "50": ("Zaragoza", "Zaragoza", "02"),
    "51": ("Ceuta", "Ceuta", "18"),
    "52": ("Melilla", "Melilla", "19"),
}

# Articles that the INE moves to the end of a name ("Palmas de Gran Canaria, Las").
TRAILING_ARTICLES = frozenset(
    {"El", "La", "Los", "Las", "Lo", "L'", "Els", "Les", "Es", "Sa", "Ses", "A", "O", "As", "Os"}
)


def to_display_name(official_name: str) -> str:
    """Convert an INE official name to natural word order.

    Examples:
        "Palmas de Gran Canaria, Las" -> "Las Palmas de Gran Canaria"
        "Hospitalet de Llobregat, L'" -> "L'Hospitalet de Llobregat"
        "Alicante/Alacant" -> "Alicante/Alacant" (unchanged)

    Bilingual names separated by "/" are converted part by part.
    """
    parts = [part.strip() for part in official_name.split("/")]
    converted = []
    for part in parts:
        base, separator, article = part.rpartition(", ")
        if separator and article in TRAILING_ARTICLES:
            glue = "" if article.endswith("'") else " "
            converted.append(f"{article}{glue}{base}")
        else:
            converted.append(part)
    return "/".join(converted)
