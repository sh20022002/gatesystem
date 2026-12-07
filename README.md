# 🚗 Multi-Camera Gate Control System

A real-time automated gate access control system with priority-based dual-camera feed management, license plate recognition, and SQLite database backend.

## Features

✅ **Dual-Camera Support** - Primary and secondary feeds with automatic failover  
✅ **License Plate Detection** - AI-powered car and plate detection using FasterRCNN + Tesseract OCR  
✅ **Priority Logic** - Intelligent gate opening based on feed priority and database lookup  
✅ **GPIO Control** - Timed relay pulse for gate activation (configurable 5-second default)  
✅ **Web Dashboard** - Bootstrap UI for camera/plate management and access logs  
✅ **SQLite Database** - Persistent storage of registered plates and access history  
✅ **Real-time Logging** - File and console logging for troubleshooting  

## Architecture

```
car.py (Core System)
├── DatabaseManager       → SQLite operations
├── CameraFeed           → RTSP stream handler (threaded)
├── FeedManager          → Multi-camera orchestration
├── DetectionEngine      → FasterRCNN + Tesseract OCR
├── GateController       → GPIO relay control
└── GateControlSystem    → Main orchestrator

web_app.py (Web Interface)
├── Dashboard            → Live camera status
├── Camera Management    → Add/remove cameras
├── Plate Management     → Whitelist management
└── Access Logs          → Historical records
```

## Installation

### Prerequisites
- Python 3.8+
- PyTorch with CUDA (optional but recommended)
- OpenCV, pytesseract
- Tesseract OCR, found via the `TESSERACT_CMD` environment variable, then `PATH`, then `C:\Program Files\Tesseract-OCR\tesseract.exe`
- Flask for web UI
- RPi.GPIO (for real Raspberry Pi deployment)

### Setup

```bash
# Install dependencies
pip install torch torchvision opencv-python pytesseract flask

# Optional: For GPU acceleration
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu118

# On Raspberry Pi (for GPIO)
pip install RPi.GPIO
```

### Configuration

Edit `config.json`:

```json
{
  "cameras": [
    {
      "name": "Main Entrance",
      "url": "rtsp://192.168.1.100:554/stream",
      "priority": 1
    },
    {
      "name": "Side Gate",
      "url": "rtsp://192.168.1.101:554/stream",
      "priority": 2
    }
  ],
  "gpio": {
    "relay_pin": 17,
    "pulse_duration_sec": 5
  },
  "detection": {
    "score_threshold_high": 0.4,
    "score_threshold_low": 0.1,
    "ocr_confidence_min": 0.5
  },
  "database": {
    "path": "plates.db"
  },
  "web": {
    "host": "0.0.0.0",
    "port": 5000,
    "debug": false
  }
}
```

## Usage

### Option 1: Run Main System Only (CLI)

```python
from car import GateControlSystem

# Initialize system (mock_gpio=True for testing without hardware)
system = GateControlSystem(mock_gpio=True)

# Start the system
system.start()

# To stop: Press Ctrl+C
```

### Option 2: Run Web Dashboard + System

```bash
python web_app.py
```

Visit `http://localhost:5000` in your browser.

### Option 3: Deploy on Raspberry Pi

```bash
# SSH into RPi
ssh pi@192.168.1.50

# Clone/upload project, install dependencies
python web_app.py
```

## Gate Logic

### Primary Feed (Priority 1)
- **Plate IN DB** → ✅ **OPEN GATE** (log as PRIMARY/OPEN)
- **Plate NOT in DB** → ❌ **DENY** (log as PRIMARY/DENIED)
- **OCR Failure** → ⚠️ **ALERT** (no gate), manual override available

### Secondary Feed (Priority 2)
- Used **ONLY** if primary feed is unavailable
- **Plate IN DB** → ✅ **OPEN GATE** (log as SECONDARY/OPEN)
- **Plate NOT in DB** → ❌ **DENY**

## Database Management

### Add Plate via Python

```python
from car import DatabaseManager

db = DatabaseManager('plates.db')
db.add_car(
    plate='ABC-1234',
    model='Toyota Camry',
    year=2020,
    owner='John Doe',
    address='123 Main St'
)
```

### Add Plate via Web UI

1. Navigate to `http://localhost:5000`
2. Click **"+ Add Plate"**
3. Fill in plate number and vehicle info
4. Click **"Add"**

### View Access Logs

```python
logs = db.get_access_logs(limit=100)
for log in logs:
    print(f"{log['timestamp']}: {log['plate']} - {log['action']} ({log['source']})")
```

## Testing

### Test Without Cameras

```python
from car import GateControlSystem

# Run with mock GPIO (no hardware required)
system = GateControlSystem(mock_gpio=True)
system.db.add_car('TEST-123')
system.start()
```

### Test Gate Pulse

Via Web UI: Dashboard → **"Test Gate Pulse"** button

Or Python:
```python
system.gate_controller.open_gate()
```

### Test with Sample Image

```python
from car import DetectionEngine
import cv2

engine = DetectionEngine()
img = cv2.imread('test_car.jpg')
plate, confidence, annotated_img = engine.detect_and_extract_plate(img, source_feed_id=1)
print(f"Plate: {plate}, Confidence: {confidence}")
```

## Troubleshooting

### Camera Not Connecting

**Issue**: `Camera disconnected (retries exceeded)`

**Solution**:
- Check RTSP URL format: `rtsp://192.168.x.x:554/stream`
- Test URL with VLC: `Media → Open Network Stream → rtsp://...`
- Verify camera is online and port 554 is accessible
- Check firewall rules

### Tesseract Not Found

**Issue**: `Error: tesseract is not installed`

**Solution**:
- Windows: Install from [GitHub](https://github.com/UB-Mannheim/tesseract/wiki)
- Set path in `car.py` line 33:
  ```python
  pytesseract.pytesseract.tesseract_cmd = r"C:\path\to\tesseract.exe"
  ```

### GPIO Permission Denied

**Issue**: `Permission denied: /dev/mem`

**Solution**:
- Run with `sudo`: `sudo python web_app.py`
- Or add user to gpio group: `sudo usermod -a -G gpio $USER`

### No Plates Detected

**Issue**: High-confidence cars detected but no plates extracted

**Solution**:
- Check OCR confidence threshold (default 0.5)
- Verify Tesseract is working: `tesseract test_plate.png -`
- Lower `score_threshold_high` to 0.3 if cars aren't detected
- Ensure plates are clearly visible in image

## Performance Notes

- **Inference latency**: ~500ms per frame (GPU: ~100ms)
- **Frame buffer**: Latest frame only (prevents lag)
- **Gate pulse**: Non-blocking thread (doesn't freeze main loop)
- **Database**: SQLite, suitable for single-node deployment
- **Web dashboard**: Updates every 10 seconds

## Hardware Requirements

### Minimum (Software Testing)
- Windows/Linux laptop
- 4GB RAM
- CPU: Intel i5/AMD Ryzen 5

### Recommended (Production)
- Raspberry Pi 4B (8GB)
- GPU: NVIDIA Jetson for <100ms inference
- GPIO relay (5V relay + transistor)
- 2x IP cameras (PoE preferred)
- Storage: 32GB microSD (for logs + database)

## File Structure

```
yolo_test/
├── car.py               # Core system
├── web_app.py           # Web interface
├── config.json          # Configuration
├── plates.db            # SQLite database (created at runtime)
├── gate_system.log      # System log file
├── *.jpg                # Test images
└── README.md            # This file
```

## Security Considerations

⚠️ **Production Deployment**:
- Use HTTPS for web dashboard
- Implement authentication (Flask-Login)
- Run Flask behind reverse proxy (Nginx)
- Restrict camera URL access to LAN only
- Store credentials in environment variables
- Enable firewall rules

## Deployment on Raspberry Pi

```bash
# 1. Copy files to RPi
scp -r yolo_test pi@192.168.1.50:~/

# 2. SSH and install
ssh pi@192.168.1.50
cd ~/yolo_test
pip install torch torchvision opencv-python pytesseract flask RPi.GPIO

# 3. Configure GPIO pin in config.json

# 4. Run system
python web_app.py &

# 5. Access dashboard from phone/laptop
# http://192.168.1.50:5000
```

## License

This project is provided as-is for educational and access control purposes.

---

**Questions?** Check logs with:
```bash
tail -f gate_system.log
```
