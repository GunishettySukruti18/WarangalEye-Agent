
"""
Writer agent for WarangalEye Agent.
Generates a professional HTML email digest.
"""

from html import escape
from schemas.hospital import Hospital



def format_evidence(evidence):
    """Format information with its source link."""

    value = escape(evidence.value)

    if (
        evidence.value != "Not available"
        and evidence.source_url
        and evidence.source_url.startswith(("https://", "http://"))
    ):
        url = escape(evidence.source_url, quote=True)
        return f'{value} <a href="{url}">View source</a>'

    return value



def generate_email_digest(
    hospitals: list[Hospital],
    changes: list[dict] | None = None,
    fresh_hospital_names: list[str] | None = None,
    research_status: str = "successful"
):
    """Generate an HTML email containing hospital information."""

    fresh_hospital_names = {
        name.strip().lower()
        for name in (fresh_hospital_names or [])
    }

    if research_status == "successful":
        research_notice = (
            "<p style='color: #16803c;'>"
            "Today's research successfully updated hospital records."
            "</p>"
        )
    else:
        research_notice = (
            "<p style='color: #b7791f; font-weight: bold;'>"
            "No hospital records were successfully updated today. "
            "This digest contains previously saved information."
            "</p>"
        )

    hospital_sections = ""

    for hospital in hospitals:
        hospital_key = hospital.hospital_name.value.strip().lower()

        if hospital_key in fresh_hospital_names:
            freshness_status = "Updated today"
            status_color = "#16803c"
        else:
            freshness_status = "Previously saved"
            status_color = "#b7791f"

        facilities = ""

        for facility in hospital.facilities:
            facilities += (
                f"<li>{format_evidence(facility)}</li>"
            )

        if not facilities:
            facilities = "<li>Not available</li>"

        doctors = ""

        for doctor in hospital.doctors:
            doctors += f"""
            <div class="doctor">
                <strong>{format_evidence(doctor.name)}</strong>
                <p>Qualification: {format_evidence(doctor.qualification)}</p>
                <p>Specialization: {format_evidence(doctor.specialization)}</p>
                <p>Experience: {format_evidence(doctor.experience)}</p>
                <p>Consultation Timings:
                    {format_evidence(doctor.consultation_timings)}
                </p>
            </div>
            """

        if not doctors:
            doctors = "<p>No doctor details found.</p>"

        hospital_sections += f"""
        <div class="hospital">
            <h2>{format_evidence(hospital.hospital_name)}</h2>

            <p style="color: {status_color}; font-weight: bold;">
                Record status: {freshness_status}
            </p>

            <p><strong>Address:</strong>
                {format_evidence(hospital.address)}</p>

            <p><strong>Contact:</strong>
                {format_evidence(hospital.contact_number)}</p>

            <p><strong>Working Hours:</strong>
                {format_evidence(hospital.working_hours)}</p>

            <p><strong>Website:</strong>
                {format_evidence(hospital.website)}</p>

            <p><strong>Rating:</strong>
                {format_evidence(hospital.rating)}</p>

            <h3>Facilities</h3>
            <ul>{facilities}</ul>

            <h3>Doctors</h3>
            {doctors}
        </div>
        """

    if not hospital_sections:
        hospital_sections = "<p>No hospital records available.</p>"

    change_sections = ""

    for change in changes or []:
        change_items = "".join(
            f"<li>{escape(str(item))}</li>"
            for item in change.get("changes", [])
        )

        change_sections += f"""
        <div class="change">
            <strong>{escape(change.get("hospital_name", "Hospital"))}</strong>
            <p>Status: {escape(change.get("status", "Not available"))}</p>
            <ul>{change_items}</ul>
        </div>
        """

    if not change_sections:
        change_sections = "<p>No changes detected.</p>"

    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <title>WarangalEye Daily Digest</title>
    </head>

    <body style="font-family: Arial, sans-serif;
                 background-color: #f4f7fa;
                 padding: 20px;">

        <div style="max-width: 700px; margin: auto;
                    background: white; padding: 25px;
                    border-radius: 10px;">

            <h1 style="color: #087f8c;">
                WarangalEye Daily Digest
            </h1>

            <p>Your daily eye healthcare research update
               for Warangal, Telangana.</p>

            <hr>

            {research_notice}

            <h2>Eye Hospitals</h2>
            {hospital_sections}

            <hr>

            <h2>Detected Changes</h2>
            {change_sections}

            <hr>

            <p style="color: #777; font-size: 12px;">
                Generated automatically by WarangalEye Agent.
                Please verify important details with the
                hospital before visiting.
            </p>

        </div>

    </body>
    </html>
    """

    return html_content
