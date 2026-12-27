DIGINORTH PUBLIC APPLICATION & INNOVATION PORTAL

Developer Implementation Brief

Project: DigiNorth Ecosystem
Feature: Public Registration, Idea Submission & Skills Development Portal
Backend: Django
Integration: Existing DigiNorth Management Platform
Priority: High

1. PROJECT OVERVIEW

I want you to develop a professional public-facing application portal for DigiNorth.

The purpose of this portal is to allow people to discover DigiNorth, understand what we do, express their interests and apply to become part of the community.

We are targeting three major categories of applicants:

People who have ideas, innovations or problems they want to solve and would like to develop into real products or solutions.

People who want to learn technology skills, apply those skills to practical projects and develop demonstrable professional capabilities.

People who want to participate in both idea development and skills development.

This must not be implemented as an ordinary registration form.

It should be a complete public gateway into the DigiNorth ecosystem, with a sophisticated landing page, intelligent multi-step application form, conditional questions, application processing, notifications and integration with the existing management dashboard.

The experience should communicate one central message:

Your Ideas. Your Skills. Real-World Impact.

DigiNorth is a community and innovation ecosystem that connects people, ideas, technology, organisations and opportunities to support the growth of the technology ecosystem in Northern Nigeria.

2. CORE OBJECTIVES

The portal must achieve the following:

Attract people interested in technology and innovation.

Discover individuals with promising ideas.

Identify people interested in developing technology skills.

Understand applicants' existing abilities and interests.

Connect aspiring developers with relevant learning pathways and practical projects.

Identify people who can contribute to existing projects.

Build a database of potential community members.

Provide management with a structured way to review applications.

Convert suitable applicants into active DigiNorth community members.

Track applicants from initial registration through onboarding and participation.

The system should help us understand every applicant: who they are, what they want to achieve, what they can contribute and how DigiNorth can help them progress.

3. PUBLIC LANDING PAGE

Create a beautiful, modern and responsive public landing page.

The landing page must be accessible without requiring users to log in.

3.1 Navigation

Include:

DigiNorth logo.

Home.

About DigiNorth.

What We Do.

Innovation & Projects.

Community.

Contact.

Join DigiNorth (prominent CTA).

Navigation must work properly on desktop and mobile.

3.2 Hero Section

Main headline:

Have an Idea? Have a Skill You Want to Develop? Let's Build Something Real.

Supporting text:

DigiNorth brings together innovators, aspiring developers, creative thinkers and technology enthusiasts to collaborate, develop ideas, solve real-world problems and contribute to the growth of the technology ecosystem in Northern Nigeria.

Primary CTA: Join DigiNorth.

Secondary CTA: Explore What We Do.

Use a strong visual composition featuring African students, developers, innovators and people collaborating in a technology environment.

Do not make the landing page look like a government registration website or a basic corporate template.

3.3 What DigiNorth Offers

Create visually attractive sections explaining:

A. Innovation and Idea Development

For people who have ideas, problems they want to solve or products they would like to build.

They should be able to submit their ideas and express the support they need.

B. Skills and Practical Development

For people who want to develop technology skills and apply their knowledge through practical projects.

The Emerging Tech Academy owns structured technical teaching and formal learning pathways. DigiNorth facilitates collaboration, ecosystem participation and opportunities to apply acquired knowledge.

C. Collaboration and Community

Connect people with other developers, designers, innovators, mentors and organisations.

D. Projects and Opportunities

Create opportunities for members to contribute to projects, demonstrate their abilities, build portfolios and establish useful professional connections.

Do not promise employment, funding, certification or guaranteed project selection.

3.4 How It Works

Present a visual five-step process:

Register.

Tell us about your interests and goals.

Get your application reviewed.

Connect with relevant people and opportunities.

Collaborate, build and grow.

3.5 Community Showcase

Create a section that can display:

Community activities.

Technology projects.

Events and engagements.

People collaborating.

Innovation showcases.

Success stories.

This section should be manageable from the management dashboard. Do not hardcode all its content.

3.6 Final CTA

Headline:

Your Journey Starts Here.

Supporting text:

Whether you have an idea to develop, a skill to build or a desire to contribute to something meaningful, there is a place for you in the DigiNorth community.

CTA: Start Your Application.

4. APPLICATION SYSTEM

This is the most important functional component.

Build a multi-step registration form with conditional fields.

The form must be intuitive, attractive and easy to complete, particularly on mobile devices.

Show applicants their current progress, allow them to move between completed steps and preserve entered information when navigating backwards.

STEP 1: PERSONAL INFORMATION

Collect:

Full name.

Email address.

Phone number.

WhatsApp number (if different).

Country.

State.

City.

Institution or organisation.

Course of study or professional field.

Current status:

Undergraduate.

Graduate.

Employed.

Entrepreneur.

Other.

Make only necessary fields mandatory.

STEP 2: AREA OF INTEREST

Allow applicants to select multiple options.

Options:

I have an idea I want to develop.

I want to learn technology skills.

I want to work on practical projects.

I want to collaborate with other developers.

I want mentorship and professional guidance.

I want to connect with technology opportunities.

I want to contribute my existing skills to projects.

Applicants must be allowed to select multiple interests.

The system must use their selections to determine which subsequent sections are displayed.

For example:

Idea development only: show the idea submission section.

Skills development only: show the skills section.

Both: show both sections.

Other interests: collect the relevant additional information.

Do not force applicants into only one category.

5. IDEA DEVELOPMENT APPLICATION

Display this section when the applicant selects idea development.

Collect the following information.

5.1 Idea Information

Idea/project title.

Category of the idea.

Description of the problem.

Proposed solution.

Target audience or beneficiaries.

Why the problem matters.

What makes the proposed solution useful or different.

Categories should include:

Education.

Healthcare.

Agriculture.

Finance.

Transportation.

Artificial Intelligence.

Business and commerce.

Security.

Energy.

Community development.

Government and public services.

Other.

5.2 Development Stage

Allow the applicant to select:

I only have an idea.

I am researching the problem.

I have started planning the solution.

I have designed a prototype.

I am currently developing it.

I already have a working product.

5.3 Support Required

Allow multiple selections:

Software development.

UI/UX design.

Hardware development.

Technical mentorship.

Business development.

Product management.

Market research.

Team members.

Partnership connections.

Other.

5.4 Team and Commitment

Ask:

Do you currently have a team?

If yes, how many people?

Are you willing to work with other people?

How many hours can you commit weekly?

When would you like to start?

5.5 Attachments

Allow optional uploads such as:

Concept documents.

Project proposals.

Designs.

Prototype images.

Relevant supporting documents.

Validate file size, file type and security before storing uploads.

Idea submissions must remain private and must not automatically become public showcase content.

6. SKILLS DEVELOPMENT APPLICATION

Display this section when the applicant selects skills development.

The purpose is to understand what the applicant wants to learn and how they intend to apply the knowledge.

6.1 Skills of Interest

Allow multiple selections:

Web development.

Software engineering.

Mobile application development.

Artificial Intelligence and Machine Learning.

Data science and analytics.

Cybersecurity.

Cloud computing.

DevOps.

UI/UX design.

Robotics and embedded systems.

Electronics and hardware development.

Product management.

Graphic design.

Digital media.

Other.

6.2 Existing Skill Level

Options:

Complete beginner.

Beginner with some exposure.

Intermediate.

Advanced.

6.3 Experience

Ask:

Have you built any project before?

What technologies or tools have you used?

Have you worked with a team before?

Do you have a portfolio or GitHub account?

Have you participated in any technology programme?

Portfolio and GitHub links should be optional.

6.4 Learning Objectives

Ask:

Why do you want to develop this skill?

What would you like to be able to build?

What problems would you like to solve with the skill?

What do you hope to achieve within six months?

6.5 Practical Experience

This section is especially important.

Ask:

Are you interested in applying your knowledge to real projects while learning?

Are you willing to collaborate with other people?

Are you willing to receive feedback and improve your work?

Would you like to contribute to existing projects?

Are you interested in building a portfolio through practical contributions?

We want people who understand that learning technology involves applying knowledge, solving problems, collaborating and building.

Do not present this as a guaranteed internship or employment placement.

7. COMMITMENT AND COMMUNITY PARTICIPATION

Every applicant must complete this section.

Ask:

Why do you want to join DigiNorth?

What do you hope to achieve through the community?

How many hours can you realistically commit weekly?

Are you available for physical or virtual meetings?

Are you willing to participate in community activities?

Are you willing to collaborate with other members?

What value or skills can you contribute to the community?

Collect availability:

Weekdays.

Weekends.

Both.

Flexible.

Also collect preferred participation mode:

Physical.

Virtual.

Hybrid.

8. DECLARATION AND SUBMISSION

Before submission, display a summary of the applicant's information.

Allow the applicant to review and edit their answers.

Include consent checkboxes for:

Permission to store and process submitted information for application review and community administration.

Permission to receive DigiNorth communication and updates.

Agreement to follow the community's applicable participation guidelines.

Marketing or optional promotional consent should be separate from necessary application processing consent.

Include links to the Privacy Policy and Terms of Participation.

On successful submission:

Generate a unique application reference.

Save the complete application.

Display a success screen.

Send a confirmation email.

Notify the authorised management team.

Success message:

Your Application Has Been Received!

Thank you for your interest in DigiNorth.

We have successfully received your application. Our team will review the information you provided and communicate the next steps.

Your application reference is: [GENERATED REFERENCE].

9. MANAGEMENT DASHBOARD INTEGRATION

This application system must integrate with the existing DigiNorth management platform.

Do not build a separate, disconnected administration system.

Applications submitted through the public page must appear in the existing management dashboard.

9.1 Application Overview

Display statistics:

Total applications.

New applications.

Applications under review.

Idea development applicants.

Skills development applicants.

Applicants interested in both.

Shortlisted applicants.

Invited applicants.

Onboarded applicants.

Waitlisted applicants.

Provide charts showing:

Applications over time.

Interest distribution.

Skill distribution.

Location distribution.

Application status distribution.

9.2 Application Management

Management should be able to:

View all applications.

Search applicants by name, email and phone.

Filter by interest, skill, location, institution and status.

Open individual application details.

View submitted ideas.

View applicant skills and experience.

View attachments securely.

Add internal notes.

Assign an application to a reviewer.

Update application status.

Record follow-up activities.

Set follow-up dates.

Record communication history.

Export authorised application records.

9.3 Application Review

Provide a structured review interface.

For idea applications, allow reviewers to assess:

Problem clarity.

Feasibility.

Potential impact.

Technical requirements.

Resources required.

Development complexity.

Potential collaborators.

For skills applicants, allow reviewers to assess:

Existing knowledge.

Learning objectives.

Areas of interest.

Availability.

Practical project suitability.

Potential contribution.

Do not automatically reject applicants based solely on being beginners.

10. APPLICATION STATUS WORKFLOW

Implement the following statuses:

Submitted.

Under Review.

More Information Required.

Shortlisted.

Invited.

Onboarded.

Waitlisted.

Declined.

Each status change should be recorded in an application history log.

Management should be able to add notes explaining decisions.

Applicants should receive appropriate communication when their status changes, where notification is enabled.

11. MEMBER ONBOARDING

Once an application has been approved and the applicant is onboarded:

Create or link their DigiNorth member record.

Preserve their application history.

Store their interests and skills in their member profile.

Assign the appropriate membership category.

Record their onboarding date.

Allow authorised management staff to assign follow-up responsibilities.

Make their profile available for relevant community activities and opportunities.

Avoid duplicate member records.

Use email and phone matching to detect possible existing members before creating a new record.

Do not automatically create management accounts or grant administrative permissions to applicants.

12. NOTIFICATIONS

Implement email notifications for:

Successful application submission.

Application status changes.

Requests for additional information.

Shortlisting and invitations.

Onboarding confirmation.

Create reusable email templates with DigiNorth branding.

Keep notification sending reliable. Failed email delivery must not cause a valid application submission to be lost.

13. TECHNICAL IMPLEMENTATION

Use the existing Django architecture and coding conventions.

Before implementation, inspect the existing DigiNorth codebase and identify the appropriate modules for:

Public landing page.

Application models.

Application APIs or form handlers.

Management dashboard integration.

Notifications.

Member onboarding.

Do not create duplicate models or unrelated modules when equivalent functionality already exists.

Suggested data entities

Implement or adapt the existing database structure to support:

Applicant

Personal information.

Contact information.

Location.

Education or professional background.

Application

Unique reference.

Applicant relationship.

Selected interests.

Application status.

Submission date.

Assigned reviewer.

Review history.

Idea Submission

Project information.

Problem statement.

Proposed solution.

Development stage.

Support requirements.

Team information.

Attachments.

Skills Profile

Skills of interest.

Existing proficiency.

Technologies used.

Portfolio links.

Learning objectives.

Practical project preferences.

Commitment Profile

Weekly availability.

Participation mode.

Motivation.

Contribution interests.

Application Activity

Status changes.

Reviewer notes.

Follow-up records.

Communication history.

Timestamps and responsible staff.

Use appropriate foreign keys, database constraints, indexes and validation.

Avoid storing everything in one unstructured JSON field when relational models are more suitable.

14. SECURITY AND DATA PROTECTION

This is a public-facing system, so security must be properly implemented.

Requirements:

Server-side validation for all submissions.

CSRF protection.

Secure file uploads.

File type and size validation.

Protection against spam and automated submissions.

Rate limiting.

Secure handling of personal information.

Role-based access to applications.

Audit logs for sensitive management actions.

Protection against unauthorised application access.

No exposure of applicant data through public APIs.

Proper database permissions.

Secure handling of notification credentials.

Only authorised management and assigned reviewers should access private application information.

The public must never be able to access another applicant's application.

15. UI/UX AND DESIGN REQUIREMENTS

The quality of the interface is important.

I do not want a generic two-colour website or an ordinary form.

The visual direction should be:

Modern.

Professional.

Youthful.

Innovative.

Welcoming.

People-centred.

Visually engaging.

Use a balanced palette of deep green, warm orange, off-white and charcoal, consistent with the DigiNorth brand direction.

Include:

High-quality photography.

Attractive cards.

Strong typography.

Clear visual hierarchy.

Smooth but restrained transitions.

Meaningful icons.

Good spacing.

Clear form labels.

Helpful field descriptions.

Inline validation messages.

Loading and submission states.

Empty states and error states.

The application form must work exceptionally well on mobile.

Avoid unnecessary animations that reduce performance.

Ensure accessibility, readable contrast, keyboard navigation and appropriate labels.

16. PERFORMANCE AND RELIABILITY

The portal should:

Load quickly.

Work on low-bandwidth mobile connections.

Optimise and compress images.

Avoid unnecessary API requests.

Prevent duplicate submissions.

Handle network failures gracefully.

Preserve form progress where appropriate.

Provide clear success and error feedback.

Do not sacrifice reliability for visual effects.

17. ACCEPTANCE TESTS

The feature is not complete until the following scenarios work.

Test 1: Idea Applicant

A person registers, selects idea development, submits a project idea and completes the form.

Expected result: The application is saved, a reference is generated, management receives the application and the applicant receives confirmation.

Test 2: Skills Applicant

A beginner registers, selects software development and expresses interest in practical project experience.

Expected result: The applicant's skill interests, current level, objectives and availability are saved correctly.

Test 3: Combined Applicant

A person selects both idea development and skills development.

Expected result: Both conditional sections appear and all information is saved under one application.

Test 4: Incomplete Application

A person attempts to submit without completing required fields.

Expected result: Clear validation messages appear and invalid information is not accepted.

Test 5: Duplicate Submission

A person accidentally submits the same application twice.

Expected result: The system prevents accidental duplicate records or flags the potential duplicate for management review.

Test 6: Management Review

An authorised reviewer opens an application, adds notes, assigns a follow-up and changes the status.

Expected result: All actions are saved and recorded in the activity history.

Test 7: Onboarding

Management approves an applicant and completes onboarding.

Expected result: The applicant is linked to a DigiNorth member profile without creating duplicate records.

Test 8: Security

An unauthorised user attempts to access private application information.

Expected result: Access is denied.

Test 9: Mobile Experience

Complete the entire application using a mobile browser.

Expected result: All steps, fields, uploads and submission processes work correctly.

Test 10: Practical contributions after onboarding

Submit one application for both pathways. From the existing dashboard, assign a follow-up, onboard the applicant and open their linked member profile. Repeat onboarding and confirm it returns the same member with the original application history.

Assign that member a task on a DigiNorth project. Record the member's contribution, completion date and portfolio evidence (for example, a reviewed design, pull request or demonstration). The reviewer must be able to trace the work to the member, task and project. Report assigned tasks separately from completed contributions. Registering, onboarding or receiving an assignment alone must yield zero completed contributions. Check that reopening a task updates the totals and reviewing the same work twice cannot double-count it.

Implementation ownership

Route formal teaching and structured learning pathways to Emerging Tech Academy. DigiNorth staff manage participation, project assignments, collaboration, partnerships and opportunities. A member pursuing both can retain both interests on one profile.

Start the repository review with CommunityRegistration, Project, Milestone, ProjectUpdate, ActivityLog and the email models in pages/models.py. Inspect the member hub and existing dashboard flows before choosing which records to extend. Distinguish member-attributed evidence from project-wide milestones and attendance.

18. IMPLEMENTATION PRIORITIES

Implement in the following order:

Phase 1: Public Experience

Landing page.

Public navigation.

About and programme sections.

Responsive design.

Application entry points.

Phase 2: Registration Engine

Multi-step form.

Conditional fields.

Idea development pathway.

Skills development pathway.

Commitment section.

Validation and submission.

Phase 3: Backend and Management

Database integration.

Application processing.

Management dashboard.

Search and filtering.

Review and assignment.

Application history.

Phase 4: Onboarding and Communication

Email notifications.

Application status communication.

Member record integration.

Follow-up management.

Phase 5: Quality Assurance

Security testing.

Functional testing.

Mobile testing.

Performance optimisation.

Production readiness.

19. EXECUTION INSTRUCTIONS

I want this implemented efficiently and professionally.

Please follow these instructions:

Inspect the relevant existing DigiNorth modules before making changes.

Reuse existing architecture, components, authentication and database structures wherever appropriate.

Do not rebuild unrelated parts of the platform.

Do not introduce unnecessary dependencies.

Do not spend time repeating checks that do not contribute to implementation.

Implement the complete workflow, not just the visual landing page.

Do not leave placeholder buttons, non-functional forms or hardcoded dashboard statistics.

Do not compromise existing DigiNorth functionality.

Keep the code modular, maintainable and secure.

Test the actual end-to-end application workflow.

If you discover a genuine architectural conflict or missing dependency, identify it and resolve it using the existing project conventions. Avoid stopping implementation for minor decisions that can reasonably be handled using good engineering judgement.

FINAL DEFINITION OF DONE

I expect a working public DigiNorth portal that allows a new person to:

Visit the public page.

Understand DigiNorth.

Choose their interests.

Submit an idea, skills application or both.

Receive confirmation.

Have their application appear in the management dashboard.

Be reviewed, contacted and onboarded.

Become a properly tracked DigiNorth community member.

The public page and the management system must work as one connected ecosystem.

The objective is not simply to collect registrations. The objective is to discover people, understand their potential, connect them with opportunities and turn interest into meaningful participation and practical impact.
