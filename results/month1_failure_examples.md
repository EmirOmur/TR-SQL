# Representative observed failures (EN correct, TR incorrect)

Model `qwen25_coder_7b`, zero-shot, Spider-500. Deterministic random sample (seed 7) of 8 of 104 EN-right/TR-wrong pairs. Gold SQL shown for analysis only (never in prompts).

## spider_dev_0462 (hard, db `wta_1`)

* EN question: Which year had the most matches?
* TR question: En fazla maç hangi yılda oynanmıştır?
* Gold: `SELECT YEAR FROM matches GROUP BY YEAR ORDER BY count(*) DESC LIMIT 1`
* EN pred: `SELECT year FROM matches GROUP BY year ORDER BY COUNT(*) DESC LIMIT 1`
* TR pred: `SELECT year, COUNT(*) AS match_count
FROM matches
GROUP BY year
ORDER BY match_count DESC
LIMIT 1`
* TR status: SUCCESS / column_count_mismatch 

## spider_dev_0093 (medium, db `car_1`)

* EN question: How many models does each car maker produce? List maker full name, id and the number.
* TR question: Her otomobil üreticisi kaç model üretiyor? Üreticinin tam adını, kimliğini ve model sayısını listele.
* Gold: `SELECT T1.FullName ,  T1.Id ,  count(*) FROM CAR_MAKERS AS T1 JOIN MODEL_LIST AS T2 ON T1.Id  =  T2.Maker GROUP BY T1.Id;`
* EN pred: `SELECT T1.FullName, T1.Id, COUNT(T2.Model) AS ModelCount
FROM car_makers AS T1
LEFT JOIN model_list AS T2 ON T1.Id = T2.Maker
GROUP BY T1.Id`
* TR pred: `SELECT T1.Maker, T1.FullName, COUNT(T2.Model) AS ModelCount
FROM car_makers AS T1
LEFT JOIN model_list AS T2 ON T1.Id = T2.Maker
GROUP BY T1.Maker, T1.FullName`
* TR status: SUCCESS / value_mismatch 

## spider_dev_0597 (medium, db `tvshow`)

* EN question: List the number of different series names and contents in the TV Channel table.
* TR question: TV Channel tablosundaki farklı dizi adlarının ve içeriklerin sayısını listele.
* Gold: `SELECT count(DISTINCT series_name) ,  count(DISTINCT content) FROM TV_Channel;`
* EN pred: `SELECT COUNT(DISTINCT series_name), COUNT(DISTINCT Content) FROM TV_Channel`
* TR pred: `SELECT series_name, COUNT(*) AS content_count FROM TV_Channel GROUP BY series_name, content`
* TR status: SUCCESS / row_count_mismatch 

## spider_dev_0835 (easy, db `orchestra`)

* EN question: Count the number of different nationalities of conductors.
* TR question: Orkestra şeflerinin farklı uyruklarının sayısını hesapla.
* Gold: `SELECT count(DISTINCT Nationality) FROM conductor`
* EN pred: `SELECT COUNT(DISTINCT Nationality) FROM conductor`
* TR pred: `SELECT Nationality, COUNT(*) FROM conductor GROUP BY Nationality`
* TR status: SUCCESS / column_count_mismatch 

## spider_dev_0048 (medium, db `pets_1`)

* EN question: How much does the youngest dog weigh?
* TR question: En genç köpeğin ağırlığı ne kadardır?
* Gold: `SELECT weight FROM pets ORDER BY pet_age LIMIT 1`
* EN pred: `SELECT MIN(weight) FROM Pets WHERE PetType = 'dog'`
* TR pred: `SELECT AVG(weight) FROM Pets WHERE PetType = 'Köpek' AND pet_age = (SELECT MIN(pet_age) FROM Pets WHERE PetType = 'Köpek')`
* TR status: SUCCESS / value_mismatch 

## spider_dev_0059 (extra, db `pets_1`)

* EN question: Find the first name of students who have both cat and dog pets .
* TR question: Hem kedisi hem de köpeği olan öğrencilerin adlarını bul.
* Gold: `select t1.fname from student as t1 join has_pet as t2 on t1.stuid  =  t2.stuid join pets as t3 on t3.petid  =  t2.petid where t3.pettype  =  'cat' intersect select t1.fname from student as t1 join has_pet as t2 on t1.stuid  =  t2.stuid join pets as t3 on t3.petid  =  t2.petid where t3.pettype  =  'dog'`
* EN pred: `SELECT T1.Fname FROM Student AS T1 JOIN Has_Pet AS T2 ON T1.StuID = T2.StuID JOIN Pets AS T3 ON T2.PetID = T3.PetID WHERE T3.PetType = 'cat' INTERSECT SELECT T1.Fname FROM Student AS T1 JOIN Has_Pet AS T2 ON T1.StuID = T2.StuID JOIN Pets AS T3 ON T2.PetID = T3.PetID WHERE T3.PetType = 'dog'`
* TR pred: `SELECT T1.Fname, T1.Lname FROM Student AS T1 JOIN Has_Pet AS T2 ON T1.StuID = T2.StuID WHERE T2.PetID IN (SELECT PetID FROM Pets WHERE PetType = 'hem kedisi' OR PetType = 'köpeği')`
* TR status: SUCCESS / column_count_mismatch 

## spider_dev_0721 (hard, db `world_1`)

* EN question: Give the name of the country in Asia with the lowest life expectancy.
* TR question: Asya'da yaşam beklentisi en düşük ülkenin adını ver.
* Gold: `SELECT Name FROM country WHERE Continent  =  "Asia" ORDER BY LifeExpectancy LIMIT 1`
* EN pred: `SELECT Name FROM country WHERE Continent = 'Asia' ORDER BY LifeExpectancy ASC LIMIT 1`
* TR pred: `SELECT Name FROM country WHERE LifeExpectancy = (SELECT MIN(LifeExpectancy) FROM country WHERE Name LIKE '%Asya%')`
* TR status: SUCCESS / row_count_mismatch 

## spider_dev_0062 (extra, db `pets_1`)

* EN question: What major is every student who does not own a cat as a pet, and also how old are they?
* TR question: Evcil hayvan olarak kedi beslemeyen her öğrencinin bölümü ve yaşı nedir?
* Gold: `SELECT major ,  age FROM student WHERE stuid NOT IN (SELECT T1.stuid FROM student AS T1 JOIN has_pet AS T2 ON T1.stuid  =  T2.stuid JOIN pets AS T3 ON T3.petid  =  T2.petid WHERE T3.pettype  =  'cat')`
* EN pred: `SELECT T1.Major, T1.Age FROM Student AS T1 WHERE T1.StuID NOT IN (SELECT StuID FROM Has_Pet AS T2 JOIN Pets AS T3 ON T2.PetID = T3.PetID WHERE T3.PetType = 'cat')`
* TR pred: `SELECT T1.Major, T1.Age 
FROM Student AS T1 
WHERE T1.StuID NOT IN (SELECT StuID FROM Has_Pet AS T2 JOIN Pets AS T3 ON T2.PetID = T3.PetID WHERE T3.PetType = 'Cat')`
* TR status: SUCCESS / row_count_mismatch 
