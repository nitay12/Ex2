Present (נוכח) - Smart Academic Attendance & Feedback

Present (נוכח) is a zero-installation, account-free web application designed to solve the challenges of large-scale university lectures. It provides seamless acoustic-based attendance, real-time anonymous feedback, and AI-driven post-lesson insights and homework reviews, all while prioritizing student privacy.

✨ Core Features

Acoustic Attendance (No Cheating): Uses near-ultrasonic, rotating sound tones (MFSK at 18kHz) broadcasted from the lecturer's laptop to check students in automatically. Automatically falls back to 16kHz if over 40% of the class experiences reception issues.

Campus Wi-Fi Verification: Cross-references check-ins with the university's IP ranges to reduce false flags and ensure physical presence.

Zero Setup for Students: No accounts, no app downloads. Just a URL.

Anonymous Live Interaction: Students receive a temporary token to participate in polls, signal confusion ("Too fast", "Didn't understand"), and ask questions without exposing their identity.

AI-Powered Live Clarifications: An integrated LLM intercepts student questions and privately offers instant clarifications based on recent lecture topics to reduce the lecturer's load.

Smart Lesson Reports: AI transcriptions generate timelines of peak confusion. If over 30% of the class flags a specific topic, the LLM generates a focused summary for the students.

Formative Homework Reviews: Students submit PDFs. The LLM compares submissions against the lecturer's solution and 3 random class submissions to provide constructive, non-graded feedback and class-wide pattern insights.

🛠️ Architecture & Tech Stack

Backend: Python 3, FastAPI, SQLite (WAL mode).

Frontend: Pure HTML/CSS/JS (Vanilla, No frameworks). Hebrew Native (RTL).

Communication: HTTP Polling (every 1-2 seconds).

LLM & STT: Pluggable adapters (llm.py, transcription.py) for AI services.

🚀 Installation & Setup (For Server Admins / Lecturers)

Prerequisites

Python 3.9+

Standard web server environment with HTTPS (Crucial: Browsers require HTTPS to allow microphone access for the acoustic modem).

1. Clone & Install

git clone <repository_url>
cd present
python -m venv .venv
source .venv/bin/activate  # On Windows: .\.venv\Scripts\activate
pip install -r requirements.txt


2. Configuration (Environment Variables)

The system relies on a few critical environment variables. These are managed via context.py / config.py. Set these in your deployment environment (or a .env file):

NOCHACH_CAMPUS_NETWORKS: The CIDR block of your campus Wi-Fi (e.g., 132.69.0.0/16). Used to silently verify student presence.

NOCHACH_LLM_API_KEY: API key for the LLM provider (for question grouping, homework review, and summaries).

NOCHACH_STT_API_KEY: API key for the Speech-to-Text provider (for lesson transcriptions).

Lecturer Private Key: (Refer to your config.py for the exact variable name) Used to generate the private access link for the dashboard.

3. Running the Server

uvicorn main:app --host 0.0.0.0 --port 8000


Note: In production, deploy behind a reverse proxy (like Nginx) with SSL certificates.

👨‍🏫 Lecturer Guide

Starting a Lesson

Navigate to your Private Lecturer Link (Do not share this link with students).

Click Start Lesson.

Enter the Lesson Title, Expected Number of Students, and (optionally) the Topics you plan to cover.

Once started, the Acoustic Broadcast will begin automatically from your laptop speakers. Keep your volume up.

Dashboard vs. Projector View

Lecturer Dashboard: This is your private control center. Here you see live attendance, suspicious flags, incoming anonymous questions, and poll controls.

Projector View: Click the "Open Projector View" button and drag this new tab to the classroom projector. It is completely isolated and safe. It will only show the QR Fallback code (which rotates every 5 seconds) and Poll results only when you explicitly choose to reveal them.

Live Interactions

Next Topic: Click "Next Topic" as you transition through the lecture. This anchors student feedback to the correct subject.

Confusion Alerts: If >30% of the checked-in students click "Didn't Understand" for the current topic, you will get a prominent alert on your dashboard to revisit the material.

Live Questions: The LLM will group similar incoming questions every ~60 seconds. You can mark questions as "Answered in Class".

Ending the Lesson & Reports

Click End Lesson. The QR fallback will automatically show on the projector 5 minutes before the scheduled end time.

Generate Report: Upload the audio/video recording of the class and your PDF slides. The AI will transcribe the audio, map out confusion peaks, and draft answers for any questions you missed.

Review Answers: Approve, edit, or reject the AI-drafted answers before they are published to the students' portal.

Homework Management

Create an exercise with requirements, criteria, a deadline, and upload your solution PDF.

After the deadline passes, click Start Review.

The LLM will anonymize submissions, compare them against your solution and peer submissions, and generate feedback.

Review the AI's feedback and click Release to Students when ready.

🎓 Student Guide

First-Time Setup

Connect to the Campus Wi-Fi (Recommended for smoother check-in).

Navigate to the app URL provided by the university.

Enter your Student ID and Name. This is saved locally on your device; you will not need to enter it again.

Checking In

Make sure the lecturer has started the lesson.

Click "I'm Here".

Your phone will prompt you for microphone access. The app only listens for a specific ultrasonic frequency; it never records or stores your voice.

Keep your screen on. Within seconds, you will see a "Checked In" success screen.

Troubleshooting: If your phone cannot hear the sound (or if the mic is broken), look at the classroom projector and click "Ask for QR" on your phone to scan the fallback code.

During the Lesson (Anonymous Participation)

Once checked in, you receive a temporary, anonymous token. The lecturer will not know your identity when you use these features:

Reactions: Tap "Didn't understand", "Slower", or "Example".

Topic Tracking: You will see the current topic being taught. You can mark specific topics as confusing.

Questions: Type a question. The AI might instantly reply with a hint (e.g., "Did you mean X? It was on the previous slide"). If not, it goes securely to the lecturer's private screen.

Polls: When the lecturer starts a poll, it will automatically pop up on your screen. Select your answer (A-D) and your confidence level. You can change your answer until the poll is closed.

After the Lesson (Study & Homework)

Lesson Summaries: Visit the app after class to see the lecturer's approved answers to class questions. If a topic was particularly hard for the class (>30% confusion), you will find a special AI-generated summary for that topic.

Homework Submission: Upload your PDF via the app using just your Student ID. You can replace the file anytime before the deadline.

Feedback: Once the lecturer releases the reviews, you will get detailed, formative feedback showing how you can improve based on the lecturer's criteria and general class patterns. There are no grades or rankings.

🧪 Testing

To run the automated test suite (which uses a mocked LLM, mocked Transcriber, and a fake injectable clock):

pytest -q


Tests cover HTTP APIs, DB operations, timing mechanisms (grace periods, windows), and interaction flows without requiring a real browser or microphone.
