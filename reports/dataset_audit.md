# Dataset audit

Generated: 2026-12-16T00:57:55+00:00  
Dataset version: `4007646f15c4` (verified: **False**)

## spider_500

* Source: `data/turkish/spider_500.all_human_verified.jsonl` (sha256 `10bb1079a6cc4f45…`)
* Questions: **500** (expected 500)
* Databases: 20 — {'battle_death': 6, 'car_1': 49, 'concert_singer': 20, 'course_teach': 11, 'cre_Doc_Template_Mgt': 35, 'dog_kennels': 39, 'employee_hire_evaluation': 16, 'flight_2': 44, 'museum_visit': 6, 'network_1': 33, 'orchestra': 23, 'pets_1': 26, 'poker_player': 21, 'real_estate_properties': 3, 'singer': 18, 'student_transcripts_tracking': 38, 'tvshow': 25, 'voter_1': 6, 'world_1': 54, 'wta_1': 27}
* Difficulty: {'easy': 115, 'extra': 82, 'hard': 78, 'medium': 225}
* Category: {'None': 500}
* Verification status: {'human_verified': 500}
* Translation status: {'human_verified': 500}
* Turkish questions containing Turkish-specific letters: 498

### Issue counts

| Issue | Count |
|---|---:|
| translation_review_csv_differs | 480 |
| whitespace_question_en | 2 |

Identical gold SQL groups (same DB): 109  
Similar SQL-template groups (literals masked, same DB): 114

Groups (first 15): spider_dev_0002,spider_dev_0003; spider_dev_0006,spider_dev_0007; spider_dev_0008,spider_dev_0009; spider_dev_0039,spider_dev_0040; spider_dev_0045,spider_dev_0046; spider_dev_0051,spider_dev_0052; spider_dev_0057,spider_dev_0058; spider_dev_0059,spider_dev_0060; spider_dev_0061,spider_dev_0062; spider_dev_0069,spider_dev_0070; spider_dev_0071,spider_dev_0072; spider_dev_0073,spider_dev_0074; spider_dev_0081,spider_dev_0082; spider_dev_0093,spider_dev_0094; spider_dev_0095,spider_dev_0096

### Errors and warnings (first 40)

| id | severity | issue | detail |
|---|---|---|---|
| spider_dev_0009 | warning | whitespace_question_en | 'What are  the different countries with singers above age 20?' |
| spider_dev_0190 | warning | whitespace_question_en | 'Return the number of  airports.' |

## native_200

* Source: `data/turkish/sorular_v1.1.xlsx` (sha256 `5dea24c5d3619ebe…`)
* Questions: **200** (expected 200)
* Databases: 3 — {'istanbul_rayli': 60, 'izmir_ilce': 70, 'izmir_ulasim': 70}
* Difficulty: {'kolay': 26, 'orta': 89, 'zor': 69, 'çok zor': 16}
* Category: {'A': 40, 'B': 40, 'C': 40, 'D': 40, 'E': 40}
* Verification status: {'human_verified': 200}
* Translation status: {'None': 200}
* Turkish questions containing Turkish-specific letters: 199

### Issue counts

No issues detected.

Identical gold SQL groups (same DB): 0  
Similar SQL-template groups (literals masked, same DB): 13

Groups (first 15): tr_002,tr_021; tr_003,tr_020; tr_004,tr_009,tr_010; tr_005,tr_007; tr_011,tr_013; tr_071,tr_108; tr_073,tr_079; tr_074,tr_082; tr_077,tr_104; tr_081,tr_102; tr_089,tr_106; tr_146,tr_148; tr_149,tr_162

