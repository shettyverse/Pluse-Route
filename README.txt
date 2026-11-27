TO EXECUTE THE PROGRAM RUN THE FOLLOWING COMMNADS IN TERMINAL

# Terminal 1: Start the Dashboard Web Server
cd /home/shetty/Engineering/CN/Project/frontend
python3 server.py --results ../backend/results --port 8080

# Terminal 2: Generate a run to watch live (or replay immediately)
cd /home/shetty/Engineering/CN/Project/frontend
python3 demo_writer.py --speed 1

Open http://localhost:8080 in your browser:

