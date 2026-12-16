SELECT COUNT(Singer_ID) AS Number_of_Singers FROM singer;
SELECT COUNT(Singer_ID) AS Total_Singers FROM singer;
SELECT Name, Country, Age  FROM singer  ORDER BY Age DESC;
SELECT Name, Country, Age FROM singer ORDER BY Age DESC
SELECT AVG(Age) AS Average_Age, MIN(Age) AS Minimum_Age, MAX(Age) AS Maximum_Age FROM singer WHERE Country = 'France';
