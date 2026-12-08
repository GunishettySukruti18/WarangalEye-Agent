
from database.db import initialize_database, get_all_hospitals

# Create the database and table
initialize_database()

# Retrieve hospital records
hospitals = get_all_hospitals()

print("Total hospitals stored:", len(hospitals))
print("Database test completed!")
