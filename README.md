# Smart shift scheduler

This shift scheduler uses Python to intelligently generate employee schedules based on staffing requirements, employee availability, and target hours for each employee.

It uses NumPy to efficiently manipulate arrays representing schedules and makes use of simulated annealing to approach the right solution without an exhaustive search.

This project was mainly an exercise in using NumPy for manipulating arrays. As such, the scheduling script (scheduler.py) is mostly hand-written, but the server code and much of the frontend is written with the assistance of AI in order to provide the scaffolding necessary to turn the app into a functional GUI app.

## How to run

With a terminal pointed at `backend`, set up the Python virtual environment and install dependencies as follows:

```
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Once this is done, run the server using:

```
python main.py
```

With a terminal pointed at `shift-scheduler`, set up the project using:

```
npm install
```

Then thereafter run the server using:

```
npm run dev
```

Navigate to `127.0.0.1:5173` in a browser to see the web app.
