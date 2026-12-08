
from agents.sender import send_email

# Read the generated HTML digest
with open("daily_digest.html", "r", encoding="utf-8") as file:
    html_content = file.read()

print("Sending WarangalEye daily digest...")

# Send the email
result = send_email(html_content)

if result:
    print("Email delivery request completed successfully!")
else:
    print("Email sending failed. Check the error above.")
