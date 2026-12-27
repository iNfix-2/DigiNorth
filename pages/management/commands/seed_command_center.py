from datetime import timedelta
import random
from django.core.management.base import BaseCommand
from django.utils import timezone
from pages.models import (
    FestivalRegistration,
    JoinSubmission,
    HackathonInvitation,
    HackathonIdeaSubmission,
    HackathonReview,
    ActivityLog,
    Announcement
)

class Command(BaseCommand):
    help = "Seed initial realistic data for DigiNorth Command Center Admin System."

    def handle(self, *args, **options):
        now = timezone.now()

        # 1. Seed Community Registrations if count is low
        community_samples = [
            ("Priya Sharma", "priya.sharma@example.com", "+2348011112222", "Lagos", "Ikeja", "AI/ML Engineer", "yes", "approved"),
            ("Arjun Mehta", "arjun.mehta@example.com", "+2348022223333", "Kano", "Kano Municipal", "Web Development", "yes", "approved"),
            ("Sarah Johnson", "sarah.johnson@example.com", "+2348033334444", "Kaduna", "Kaduna North", "Data Science", "yes", "new"),
            ("Daniel Kim", "daniel.kim@example.com", "+2348044445555", "Abuja", "FCT", "Cybersecurity", "yes", "approved"),
            ("Aisha Rahman", "aisha.rahman@example.com", "+2348055556666", "Katsina", "Katsina", "UX/UI Design", "yes", "new"),
            ("Lucas Oliveira", "lucas.oliveira@example.com", "+2348066667777", "Plateau", "Jos North", "Mobile Development", "yes", "approved"),
            ("Emma Wilson", "emma.wilson@example.com", "+2348077778888", "Sokoto", "Sokoto South", "AI/ML", "yes", "approved"),
            ("Noah Patel", "noah.patel@example.com", "+2348088889999", "Bauchi", "Bauchi", "Cloud Computing", "yes", "new"),
            ("Emmanuel Okunlola", "emmanuel@example.com", "+2348099990000", "Lagos", "Lekki", "Fullstack Developer", "yes", "approved"),
            ("Fatima Abubakar", "fatima.a@example.com", "+2348012345679", "Kano", "Dala", "Product Manager", "yes", "new"),
            ("Usman Bello", "usman.b@example.com", "+2348023456780", "Jigawa", "Dutse", "Backend Developer", "no", "new"),
            ("Zainab Ibrahim", "zainab.i@example.com", "+2348034567891", "Gombe", "Gombe", "Data Analyst", "yes", "approved"),
        ]

        for name, email, phone, state, city, skill, hackathon, status in community_samples:
            reg, _ = FestivalRegistration.objects.get_or_create(
                email=email,
                defaults={
                    "full_name": name,
                    "phone": phone,
                    "state": state,
                    "city": city,
                    "tech_skill": skill,
                    "interested_in_hackathon": hackathon,
                    "status": status,
                    "email_sent": (status == "approved")
                }
            )
            # Create invitation if approved
            if status == "approved":
                HackathonInvitation.objects.get_or_create(
                    email=email,
                    defaults={"full_name": name, "is_active": True}
                )

        # 2. Seed Hackathon Submissions
        submission_samples = [
            {
                "submission_id": "DNH26-0087",
                "idea_title": "FarmLink - AI Marketplace",
                "full_name": "Aisha Rahman",
                "email": "aisha.rahman@example.com",
                "phone": "+2348055556666",
                "location": "Katsina, Nigeria",
                "submission_type": "Team",
                "team_name": "GreenRoots Collective",
                "team_members": "Aisha Rahman (Lead), Rohan Mehta (ML Engineer), Priya Nair (Backend), Arjun Patel (UI/UX), Neha Verma (Analyst)",
                "roles": "Frontend developer, AI developer, Product manager",
                "experience_level": "Advanced",
                "one_sentence_description": "An AI-powered digital marketplace connecting smallholder farmers directly with buyers and offering micro-financing options.",
                "problem_solved": "Small-scale farmers face difficulties accessing fair prices, market information, and buyers. Lack of financial inclusion leads to income instability.",
                "proposed_solution": "FarmLink connects farmers directly to bulk buyers, provides real-time AI price insights, and offers micro-financing based on crop yield data.",
                "main_features": "AI-driven price prediction, Direct farmer-to-buyer marketplace, Micro-financing score, Crop recommendation, Multi-language support.",
                "differentiation": "Custom offline-first mobile design tailored for Northern Nigerian agricultural corridors.",
                "category": "Fintech",
                "target_beneficiaries": "Smallholder farmers, agricultural cooperatives, agri-buyers.",
                "top_tasks": "Finalize AI pricing model\nIntegrate offline SMS gateway\nDeploy staging demo",
                "challenges_risks": "Low internet penetration in rural areas; mitigated via SMS fallback.",
                "status": "under_review",
                "assigned_judge": "Dr. Covenant Iregbeyen",
                "admin_notes": "Strong market evidence; highly relevant for regional agrarian economy.",
                "scores": (5, 4, 5, 4, 4) # 22/25 => 88%
            },
            {
                "submission_id": "DNH26-0142",
                "idea_title": "GreenPulse AI",
                "full_name": "Emmanuel Okunlola",
                "email": "emmanuel@example.com",
                "phone": "+2348099990000",
                "location": "Lagos / Kano, Nigeria",
                "submission_type": "Team",
                "team_name": "Team EcoMind",
                "team_members": "Emmanuel Okunlola (Lead), Covenant I. (Tech), Kosi U. (Data)",
                "roles": "Software developer, AI specialist, Technical lead",
                "experience_level": "Professional",
                "one_sentence_description": "AI-driven solar mini-grid optimization platform for off-grid rural communities in Northern Nigeria.",
                "problem_solved": "Inefficient load distribution and battery management in off-grid solar communities lead to frequent blackouts.",
                "proposed_solution": "Smart IoT sensors and ML predictions optimize energy storage dispatch and reduce wastage by 40%.",
                "main_features": "Real-time battery health telemetry, Predictive load shifting, Automated fault alerts, Mobile billing app.",
                "differentiation": "First open-hardware integration for sub-Saharan solar mini-grids.",
                "category": "Climate / Sustainability",
                "target_beneficiaries": "Rural communities, mini-grid operators, local governments.",
                "top_tasks": "Calibrate IoT microcontrollers\nTest ML load prediction\nBuild mobile dashboard",
                "challenges_risks": "Hardware component availability; mitigated by local sourcing.",
                "status": "shortlisted",
                "assigned_judge": "Ini Esiset",
                "admin_notes": "Outstanding technical depth and clean architecture.",
                "scores": (5, 5, 5, 4, 4) # 23/25 => 92%
            },
            {
                "submission_id": "DNH26-0086",
                "idea_title": "AI Guardians",
                "full_name": "Lucas Oliveira",
                "email": "lucas.oliveira@example.com",
                "phone": "+2348066667777",
                "location": "Plateau, Nigeria",
                "submission_type": "Team",
                "team_name": "ShieldTech",
                "team_members": "Lucas Oliveira, Sarah Johnson",
                "roles": "Cybersecurity specialist, Data scientist",
                "experience_level": "Intermediate",
                "one_sentence_description": "Automated threat detection and localized phishing warning system for digital banking apps.",
                "problem_solved": "Rising mobile money fraud targeting non-literate and first-time smartphone users in regional languages.",
                "proposed_solution": "Voice-assisted AI detection system alerting users in Hausa, Fulfulde, and English during suspicious transactions.",
                "main_features": "Audio transaction risk alerts, Behavioral anomaly score, One-click freeze.",
                "differentiation": "Native Hausa voice-guided security prompts.",
                "category": "Cybersecurity",
                "target_beneficiaries": "Mobile money agents, rural banking customers.",
                "top_tasks": "Train Hausa voice synthesis model\nBenchmark latency",
                "challenges_risks": "Dataset collection for local dialects.",
                "status": "under_review",
                "assigned_judge": "Dr. Covenant Iregbeyen",
                "admin_notes": "Innovative security approach targeting financial inclusion.",
                "scores": (4, 4, 5, 4, 4) # 21/25 => 84%
            },
            {
                "submission_id": "DNH26-0085",
                "idea_title": "MediBridge",
                "full_name": "Daniel Kim",
                "email": "daniel.kim@example.com",
                "phone": "+2348044445555",
                "location": "Abuja, Nigeria",
                "submission_type": "Team",
                "team_name": "HealthSync",
                "team_members": "Daniel Kim, Noah Patel, Fatima A.",
                "roles": "Backend developer, Mobile developer",
                "experience_level": "Advanced",
                "one_sentence_description": "Telemedicine and emergency blood inventory tracking platform connecting rural clinics to state hospitals.",
                "problem_solved": "Critical blood bank shortages and lack of specialist consultations in primary healthcare centers.",
                "proposed_solution": "Real-time blood availability map and low-bandwidth video consultation module.",
                "main_features": "Live inventory mapping, USSD blood request system, Store-and-forward video consults.",
                "differentiation": "Works over 2G networks and USSD.",
                "category": "Healthcare",
                "target_beneficiaries": "Rural health workers, pregnant mothers, emergency patients.",
                "top_tasks": "Build USSD gateway\nIntegrate blood bank registry",
                "challenges_risks": "Hospital data integration hurdles.",
                "status": "shortlisted",
                "assigned_judge": "Ini Esiset",
                "admin_notes": "High social impact and feasible deployment roadmap.",
                "scores": (5, 4, 5, 4, 4) # 22/25 => 88%
            },
            {
                "submission_id": "DNH26-0083",
                "idea_title": "EduNova",
                "full_name": "Emma Wilson",
                "email": "emma.wilson@example.com",
                "phone": "+2348077778888",
                "location": "Sokoto, Nigeria",
                "submission_type": "Individual",
                "team_name": "EduNova Team",
                "team_members": "Emma Wilson",
                "roles": "UI/UX designer, Technical writer",
                "experience_level": "Intermediate",
                "one_sentence_description": "Interactive offline STEM learning tablet software for out-of-school children.",
                "problem_solved": "Millions of children in remote Northern areas lack access to quality STEM learning resources.",
                "proposed_solution": "Gamified offline app with localized stories, math puzzles, and basic coding tutorials.",
                "main_features": "Offline sync, Gamified badges, Voice explanations in Hausa.",
                "differentiation": "Designed for low-cost Android tablets with solar charging capability.",
                "category": "Education",
                "target_beneficiaries": "Primary school students, community learning centers.",
                "top_tasks": "Design 10 math modules\nConduct usability test",
                "challenges_risks": "Hardware distribution logistics.",
                "status": "under_review",
                "assigned_judge": "John Okojere",
                "admin_notes": "Inspiring educational vision.",
                "scores": (4, 3, 5, 4, 4) # 20/25 => 80%
            },
            {
                "submission_id": "DNH26-0079",
                "idea_title": "CodeForGood",
                "full_name": "Priya Sharma",
                "email": "priya.sharma@example.com",
                "phone": "+2348011112222",
                "location": "Lagos, Nigeria",
                "submission_type": "Team",
                "team_name": "Devs4North",
                "team_members": "Priya Sharma, Arjun Mehta",
                "roles": "Frontend developer, Fullstack",
                "experience_level": "Advanced",
                "one_sentence_description": "Open-source community platform linking regional tech volunteers to non-profit digital projects.",
                "problem_solved": "Local non-profits struggle with website development and data management.",
                "proposed_solution": "Skill-based matchmaking platform for civic tech volunteers.",
                "main_features": "Volunteer dashboard, Project verification, Skill badges.",
                "differentiation": "Focus on Northern Nigerian development priorities.",
                "category": "Social Impact",
                "target_beneficiaries": "NGOs, community organizations, tech volunteers.",
                "top_tasks": "Create NGO onboarding portal\nLaunch beta",
                "challenges_risks": "Volunteer retention.",
                "status": "shortlisted",
                "assigned_judge": "Abraham Salifu",
                "admin_notes": "Well-aligned with DigiNorth community mission.",
                "scores": (4, 4, 4, 4, 4) # 20/25 => 80%
            }
        ]

        for s in submission_samples:
            scores = s.pop("scores")
            sub, _ = HackathonIdeaSubmission.objects.get_or_create(
                submission_id=s["submission_id"],
                defaults=s
            )

            # Add review if not exists
            if not sub.reviews.exists():
                HackathonReview.objects.create(
                    submission=sub,
                    judge_name=sub.assigned_judge or "Dr. Covenant Iregbeyen",
                    score_innovation=scores[0],
                    score_technical=scores[1],
                    score_impact=scores[2],
                    score_design=scores[3],
                    score_presentation=scores[4],
                    comments=f"Evaluated submission '{sub.idea_title}'. Demonstrates solid value proposition and team capability."
                )

        # 3. Seed Activity Logs
        activities = [
            ("Admin", "Invitation sent to 120 participants", "invite", now - timedelta(minutes=2)),
            ("System", "New submission received: 'FarmLink - AI Marketplace' by GreenRoots Collective", "submission", now - timedelta(minutes=12)),
            ("Dr. Covenant Iregbeyen", "Judge assigned to 5 submissions", "score", now - timedelta(minutes=25)),
            ("Admin", "Shortlist approved: 5 teams for Final Round", "shortlist", now - timedelta(minutes=45)),
            ("System", "Reminder email sent to 240 hackathon interested members", "invite", now - timedelta(hours=1)),
            ("Admin", "Emmanuel Okunlola joined DigiNorth Community", "community", now - timedelta(hours=3)),
            ("System", "New submission received: 'GreenPulse AI' by Team EcoMind", "submission", now - timedelta(hours=5)),
        ]

        for actor, action, icon, created in activities:
            ActivityLog.objects.get_or_create(
                action=action,
                defaults={"actor": actor, "icon_type": icon, "created_at": created}
            )

        # 4. Seed Announcements
        announcements = [
            ("Final judging round starts tomorrow", "Judges please complete pending scoring before 5:00 PM.", "all"),
            ("Shortlist will be announced on May 16", "Top teams will be notified via email and listed on the leaderboard.", "hackathon"),
            ("Pitching schedule is now live", "Check the schedule and be on time for live presentation slots.", "all"),
        ]

        for title, msg, target in announcements:
            Announcement.objects.get_or_create(
                title=title,
                defaults={"message": msg, "target": target}
            )

        self.stdout.write(self.style.SUCCESS("DigiNorth Command Center realistic data successfully seeded."))
