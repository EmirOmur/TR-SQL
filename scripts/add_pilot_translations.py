
import json
import shutil
from pathlib import Path

path = Path("data/turkish/spider_500.jsonl")

translations = [
    "Toplam kaç şarkıcı var?",
    "Tüm şarkıcıların adlarını, ülkelerini ve yaşlarını en yaşlıdan en gence doğru sıralayarak listele.",
    "Her şarkıcının adı, ülkesi ve yaşı nedir? Sonuçları yaşa göre azalan sırada listele.",
    "En genç şarkıcının şarkısının adını ve yayımlandığı yılı göster.",
    "En genç şarkıcının tüm şarkılarının adları ve yayımlanma yılları nelerdir?",
    "20 yaşından büyük şarkıcıların geldiği farklı ülkeler hangileridir?",
    "20 yaşından büyük şarkıcılar hangi farklı ülkelerden gelmektedir?",
    "Her ülkeden kaç şarkıcı vardır?",
    "Kapasitesi 5.000 ile 10.000 arasında olan tüm istasyonların konumları ve adları nelerdir?",
    "Ortalama seyirci sayısı en yüksek olan stadyumun adı ve kapasitesi nedir?",
    "2014 veya 2015 yılında kaç konser düzenlenmiştir?",
    "2014 yılı ve sonrasında en fazla konserin düzenlendiği stadyumun adı ve kapasitesi nedir?",
    "2013 yılından sonra en fazla konserin düzenlendiği stadyumun adı ve kapasitesi nedir?",
    "En fazla konser hangi yılda düzenlenmiştir?",
    "2014 yılında konser düzenlenmeyen tüm stadyumların adları nelerdir?",
    "Her şarkıcının adı ve verdiği konser sayısı nedir?",
    "Adında 'Hey' ifadesi geçen bir şarkısı bulunan şarkıcının adı ve ülkesi nedir?",
    "Şarkılarından birinin adında 'Hey' kelimesi bulunan her şarkıcının adı ve geldiği ülke nedir?",
    "Hem 2014 hem de 2015 yılında konser düzenlenen stadyumların adları ve konumları nelerdir?",
    "Kapasitesi en yüksek olan stadyumda kaç konser düzenlenmiştir?"
]

records = [
    json.loads(line)
    for line in path.read_text(encoding="utf-8").splitlines()
    if line.strip()
]

assert len(records) == 500
assert records[0]["question_en"] == "How many singers do we have?"
assert all(records[i]["db_id"] == "concert_singer" for i in range(19))

# Önce mevcut dosyanın yedeğini al.
shutil.copy2(path, path.with_suffix(".jsonl.bak"))

for i, translation in enumerate(translations):
    records[i]["question_tr"] = translation
    records[i]["translation_status"] = "draft"
    records[i]["reviewer"] = ""
    records[i]["review_notes"] = ""

# Şüpheli orijinal ifadeleri işaretle.
records[8]["review_notes"] = "Check 'stations' versus stadiums against gold SQL and schema."
records[16]["review_notes"] = "Check substring matching against gold SQL."
records[17]["review_notes"] = "Check 'word' versus substring semantics against gold SQL."

with path.open("w", encoding="utf-8") as f:
    for record in records:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

print(f"Total records: {len(records)}")
print(f"Draft translations: {len(translations)}")
