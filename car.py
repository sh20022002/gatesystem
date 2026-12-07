import cv2
import numpy as np
import torch
import time
import json
import sqlite3
import threading
import logging
import os
import shutil
import pytesseract
from pathlib import Path
from datetime import datetime
from queue import Queue, Empty
from typing import Optional, Tuple
from torchvision import transforms
from torchvision.models.detection import (
    fasterrcnn_resnet50_fpn,
    FasterRCNN_ResNet50_FPN_Weights,
)

# ── logging setup ──────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('gate_system.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# ── config ─────────────────────────────────────────────────────────────────
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
WEIGHTS = FasterRCNN_ResNet50_FPN_Weights.DEFAULT
CAR_ID = 3
SCORE_THR_HIGH = 0.40
SCORE_THR_LOW = 0.10
# Tesseract: TESSERACT_CMD, else on PATH, else the default Windows install folder
OCR_LOCATION = (os.getenv("TESSERACT_CMD")
                or shutil.which("tesseract")
                or r"C:\Program Files\Tesseract-OCR\tesseract.exe")
pytesseract.pytesseract.tesseract_cmd = OCR_LOCATION
TESS_CFG = "--oem 3 --psm 7 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

# ── database manager ───────────────────────────────────────────────────────
class DatabaseManager:
    def __init__(self, db_path: str = "plates.db"):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        """Create database and table if not exists."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS registered_plates (
                id INTEGER PRIMARY KEY,
                plate TEXT UNIQUE NOT NULL,
                plate_type TEXT DEFAULT 'approved',
                model TEXT,
                year INTEGER,
                owner TEXT,
                address TEXT,
                added_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS access_logs (
                id INTEGER PRIMARY KEY,
                plate TEXT,
                plate_type TEXT,
                source TEXT,
                action TEXT,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS plate_samples (
                id INTEGER PRIMARY KEY,
                plate TEXT NOT NULL,
                plate_type TEXT NOT NULL,
                sample_path TEXT NOT NULL,
                added_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(plate) REFERENCES registered_plates(plate)
            )
        ''')
        conn.commit()
        conn.close()
        logger.info(f"Database initialized: {self.db_path}")
        self._migrate_existing_db()

    def _migrate_existing_db(self):
        """Migrate existing database to add plate_type column if needed."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute("PRAGMA table_info(registered_plates)")
            columns = [row[1] for row in cursor.fetchall()]

            if 'plate_type' not in columns:
                cursor.execute('ALTER TABLE registered_plates ADD COLUMN plate_type TEXT DEFAULT "approved"')
                logger.info("Added plate_type column to registered_plates")

            conn.commit()
            conn.close()
        except Exception as e:
            logger.warning(f"Migration skipped (table may already exist): {e}")

    def add_car(self, plate: str, plate_type: str = "approved", model: str = "", year: int = 0,
                owner: str = "", address: str = "") -> bool:
        """Add registered license plate to database."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO registered_plates (plate, plate_type, model, year, owner, address)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (plate.upper(), plate_type.lower(), model, year, owner, address))
            conn.commit()
            conn.close()
            logger.info(f"Added plate to DB: {plate} (type: {plate_type})")
            return True
        except sqlite3.IntegrityError:
            logger.warning(f"Plate already exists: {plate}")
            return False
        except Exception as e:
            logger.error(f"Error adding plate: {e}")
            return False

    def search_by_plate(self, plate: str) -> Optional[dict]:
        """Search for plate in database. Returns car data or None."""
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                'SELECT * FROM registered_plates WHERE plate = ?',
                (plate.upper(),)
            )
            row = cursor.fetchone()
            conn.close()
            if row:
                return dict(row)
            return None
        except Exception as e:
            logger.error(f"Error searching plate: {e}")
            return None

    def list_all_plates(self) -> list:
        """Return all registered plates."""
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM registered_plates')
            rows = cursor.fetchall()
            conn.close()
            return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error listing plates: {e}")
            return []

    def remove_plate(self, plate: str) -> bool:
        """Remove plate from database."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('DELETE FROM registered_plates WHERE plate = ?', (plate.upper(),))
            conn.commit()
            conn.close()
            logger.info(f"Removed plate from DB: {plate}")
            return True
        except Exception as e:
            logger.error(f"Error removing plate: {e}")
            return False

    def log_access(self, plate: str, source: str, action: str):
        """Log access attempt."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            car_data = self.search_by_plate(plate)
            plate_type = car_data.get('plate_type', 'unknown') if car_data else 'unknown'

            cursor.execute('''
                INSERT INTO access_logs (plate, plate_type, source, action)
                VALUES (?, ?, ?, ?)
            ''', (plate, plate_type, source, action))
            conn.commit()
            conn.close()
        except Exception as e:
            logger.error(f"Error logging access: {e}")

    def get_access_logs(self, limit: int = 100) -> list:
        """Get recent access logs."""
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                'SELECT * FROM access_logs ORDER BY timestamp DESC LIMIT ?',
                (limit,)
            )
            rows = cursor.fetchall()
            conn.close()
            return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error fetching logs: {e}")
            return []

    def get_plates_by_type(self, plate_type: str) -> list:
        """Get all plates of a specific type (approved, unapproved, vip, etc)."""
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                'SELECT * FROM registered_plates WHERE plate_type = ?',
                (plate_type.lower(),)
            )
            rows = cursor.fetchall()
            conn.close()
            return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting plates by type: {e}")
            return []

    def update_plate_type(self, plate: str, new_type: str) -> bool:
        """Update plate type (e.g., approved → unapproved)."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute(
                'UPDATE registered_plates SET plate_type = ? WHERE plate = ?',
                (new_type.lower(), plate.upper())
            )
            conn.commit()
            conn.close()
            logger.info(f"Updated {plate} type to {new_type}")
            return True
        except Exception as e:
            logger.error(f"Error updating plate type: {e}")
            return False

    def get_plate_types(self) -> list:
        """Get list of all unique plate types in database."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('SELECT DISTINCT plate_type FROM registered_plates')
            types = [row[0] for row in cursor.fetchall()]
            conn.close()
            return types if types else ['approved', 'unapproved']
        except Exception as e:
            logger.error(f"Error getting plate types: {e}")
            return ['approved', 'unapproved']

    def add_plate_sample(self, plate: str, plate_type: str, sample_path: str) -> bool:
        """Add sample image for a plate (for training/reference)."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO plate_samples (plate, plate_type, sample_path)
                VALUES (?, ?, ?)
            ''', (plate.upper(), plate_type.lower(), sample_path))
            conn.commit()
            conn.close()
            logger.info(f"Added sample for plate {plate}: {sample_path}")
            return True
        except Exception as e:
            logger.error(f"Error adding sample: {e}")
            return False

    def get_plate_samples(self, plate: str = None, plate_type: str = None) -> list:
        """Get samples for a specific plate or type."""
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            if plate:
                cursor.execute(
                    'SELECT * FROM plate_samples WHERE plate = ?',
                    (plate.upper(),)
                )
            elif plate_type:
                cursor.execute(
                    'SELECT * FROM plate_samples WHERE plate_type = ?',
                    (plate_type.lower(),)
                )
            else:
                cursor.execute('SELECT * FROM plate_samples')

            rows = cursor.fetchall()
            conn.close()
            return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error getting samples: {e}")
            return []

# ── sample manager ────────────────────────────────────────────────────────
class SampleManager:
    """Manages training samples for approved/unapproved plates."""

    def __init__(self, samples_dir: str = "samples"):
        self.samples_dir = Path(samples_dir)
        self.samples_dir.mkdir(exist_ok=True)
        self.approved_dir = self.samples_dir / "approved"
        self.unapproved_dir = self.samples_dir / "unapproved"
        self.approved_dir.mkdir(exist_ok=True)
        self.unapproved_dir.mkdir(exist_ok=True)
        logger.info(f"Sample manager initialized: {self.samples_dir}")

    def save_sample(self, plate: str, image, plate_type: str = "approved") -> str:
        """Save a sample image for a plate."""
        try:
            target_dir = self.approved_dir if plate_type.lower() == "approved" else self.unapproved_dir
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"{plate}_{timestamp}.jpg"
            filepath = target_dir / filename

            cv2.imwrite(str(filepath), image)
            logger.info(f"Saved sample: {filepath}")
            return str(filepath)
        except Exception as e:
            logger.error(f"Error saving sample: {e}")
            return None

    def get_samples_for_type(self, plate_type: str = "approved") -> list:
        """Get all sample files for a plate type."""
        try:
            target_dir = self.approved_dir if plate_type.lower() == "approved" else self.unapproved_dir
            samples = sorted(target_dir.glob("*.jpg"))
            return [str(s) for s in samples]
        except Exception as e:
            logger.error(f"Error getting samples: {e}")
            return []

    def get_sample_stats(self) -> dict:
        """Get statistics about samples."""
        approved_count = len(list(self.approved_dir.glob("*.jpg")))
        unapproved_count = len(list(self.unapproved_dir.glob("*.jpg")))
        return {
            "approved": approved_count,
            "unapproved": unapproved_count,
            "total": approved_count + unapproved_count
        }



# ── camera feed handler ────────────────────────────────────────────────────
class CameraFeed:
    def __init__(self, url: str, priority: int, name: str = "Camera"):
        self.url = url
        self.priority = priority
        self.name = name
        self.frame = None
        self.connected = False
        self.thread = None
        self.running = False
        self.cap = None

    def start(self):
        """Start capturing frames in background thread."""
        self.running = True
        self.thread = threading.Thread(target=self._capture_loop, daemon=True)
        self.thread.start()
        logger.info(f"Camera {self.name} (priority {self.priority}) started")

    def stop(self):
        """Stop capturing and release resources."""
        self.running = False
        if self.thread:
            self.thread.join(timeout=2)
        if self.cap:
            self.cap.release()
        self.connected = False
        logger.info(f"Camera {self.name} stopped")

    def _capture_loop(self):
        """Background thread: continuously capture frames."""
        retry_count = 0
        max_retries = 5

        while self.running:
            try:
                if self.cap is None:
                    self.cap = cv2.VideoCapture(self.url)
                    self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

                ret, frame = self.cap.read()

                if ret:
                    self.frame = frame
                    self.connected = True
                    retry_count = 0
                else:
                    self.connected = False
                    retry_count += 1
                    if retry_count >= max_retries:
                        logger.warning(f"Camera {self.name} disconnected (retries exceeded)")
                        self.cap.release()
                        self.cap = None
                        retry_count = 0
                    time.sleep(1)

            except Exception as e:
                logger.error(f"Error in camera {self.name}: {e}")
                self.connected = False
                if self.cap:
                    self.cap.release()
                    self.cap = None
                time.sleep(2)

    def get_frame(self) -> Optional:
        """Get latest captured frame (or None if not connected)."""
        return self.frame.copy() if self.frame is not None else None

    def is_connected(self) -> bool:
        """Check if camera is currently connected."""
        return self.connected

# ── feed manager ───────────────────────────────────────────────────────────
class FeedManager:
    def __init__(self, config_path: str = "config.json"):
        self.config_path = config_path
        self.feeds = {}
        self.load_config()

    def load_config(self):
        """Load camera configuration from file."""
        try:
            with open(self.config_path, 'r') as f:
                config = json.load(f)

            self.feeds.clear()
            for cam_config in config.get('cameras', []):
                feed = CameraFeed(
                    url=cam_config['url'],
                    priority=cam_config['priority'],
                    name=cam_config.get('name', 'Camera')
                )
                self.feeds[cam_config['priority']] = feed

            logger.info(f"Loaded {len(self.feeds)} cameras from config")
        except FileNotFoundError:
            logger.warning(f"Config file not found: {self.config_path}")
        except Exception as e:
            logger.error(f"Error loading config: {e}")

    def add_feed(self, url: str, priority: int, name: str = "Camera"):
        """Add camera feed dynamically."""
        feed = CameraFeed(url, priority, name)
        self.feeds[priority] = feed
        logger.info(f"Added feed: {name} (priority {priority})")

    def start_all(self):
        """Start all camera feeds."""
        for feed in self.feeds.values():
            feed.start()

    def stop_all(self):
        """Stop all camera feeds."""
        for feed in self.feeds.values():
            feed.stop()

    def get_primary_frame(self) -> Tuple[Optional[np.ndarray], int]:
        """Get frame from primary camera (priority 1)."""
        if 1 in self.feeds:
            frame = self.feeds[1].get_frame()
            if frame is not None:
                return frame, 1
        return None, 0

    def get_secondary_frame(self) -> Tuple[Optional[np.ndarray], int]:
        """Get frame from secondary camera (priority 2) only if primary has no car."""
        if 2 in self.feeds:
            frame = self.feeds[2].get_frame()
            if frame is not None:
                return frame, 2
        return None, 0

    def reload_config(self):
        """Reload configuration (e.g., after web UI changes)."""
        self.stop_all()
        self.load_config()
        self.start_all()

# ── detection engine ───────────────────────────────────────────────────────
class DetectionEngine:
    def __init__(self, device: str = "auto"):
        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"

        self.device = device
        self.model = fasterrcnn_resnet50_fpn(weights=WEIGHTS).eval().to(device)
        self.transform = transforms.Compose([transforms.ToTensor()])
        self.car_id = CAR_ID
        logger.info(f"Detection engine initialized on {device}")

    def extract_plate(self, gray_car_roi):
        """Extract license plate region from car ROI."""
        blur = cv2.bilateralFilter(gray_car_roi, 11, 17, 17)
        edged = cv2.Canny(blur, 30, 200)
        cnts, _ = cv2.findContours(edged, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
        cnts = sorted(cnts, key=cv2.contourArea, reverse=True)[:15]

        for c in cnts:
            peri = cv2.arcLength(c, True)
            approx = cv2.approxPolyDP(c, 0.018 * peri, True)
            if len(approx) == 4:
                x, y, w, h = cv2.boundingRect(approx)
                if w / h > 1.5:
                    return gray_car_roi[y:y+h, x:x+w]
        return None

    def detect_and_extract_plate(self, img, source_feed_id: int = 0) -> Tuple[Optional[str], float, Optional[np.ndarray]]:
        """Detect car and extract license plate. Returns (plate_text, confidence, annotated_img)."""
        try:
            img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            img_t = self.transform(img_rgb).unsqueeze(0).to(self.device)

            with torch.no_grad():
                preds = self.model(img_t)[0]

            for thr in (SCORE_THR_HIGH, SCORE_THR_LOW):
                keep = (preds["labels"] == self.car_id) & (preds["scores"] > thr)
                if keep.any():
                    break

            if not keep.any():
                logger.debug(f"No car detected in feed {source_feed_id}")
                return None, 0.0, img

            best = torch.argmax(preds["scores"] * keep)
            confidence = preds["scores"][best].item()
            x1, y1, x2, y2 = preds["boxes"][best].int().cpu().tolist()

            cv2.rectangle(img, (x1, y1), (x2, y2), (255, 0, 0), 2)

            car_roi = img[y1:y2, x1:x2]
            gray_roi = cv2.cvtColor(car_roi, cv2.COLOR_BGR2GRAY)

            plate_crop = self.extract_plate(gray_roi)
            if plate_crop is None:
                plate_crop = gray_roi

            plate_text = pytesseract.image_to_string(plate_crop, config=TESS_CFG).strip()

            if plate_text:
                cv2.putText(img, plate_text, (x1, y1 - 10),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2)
                logger.info(f"Plate detected: {plate_text} (confidence: {confidence:.2f})")

            return plate_text, confidence, img

        except Exception as e:
            logger.error(f"Detection error: {e}")
            return None, 0.0, img

# ── gate controller ────────────────────────────────────────────────────────
class GateController:
    def __init__(self, gpio_pin: int, pulse_duration_sec: float = 5, mock: bool = False,
                 serial_port: str = None, serial_baud: int = 9600):
        self.pin = gpio_pin
        self.duration = pulse_duration_sec
        self.mock = mock
        self.is_open = False
        self.pulse_thread = None
        self.serial = None

        if not mock:
            # Try Arduino serial first (Windows-friendly)
            if serial_port:
                try:
                    import serial as pyserial
                    self.serial = pyserial.Serial(serial_port, serial_baud, timeout=2)
                    logger.info(f"Arduino gate controller on {serial_port}")
                except Exception as e:
                    logger.warning(f"Serial connection failed: {e}, using mock mode")
                    self.mock = True
            else:
                # Fallback: Raspberry Pi GPIO
                try:
                    import RPi.GPIO as GPIO
                    self.GPIO = GPIO
                    GPIO.setmode(GPIO.BCM)
                    GPIO.setup(gpio_pin, GPIO.OUT)
                    GPIO.output(gpio_pin, GPIO.LOW)
                    logger.info(f"GPIO initialized on pin {gpio_pin}")
                except ImportError:
                    logger.warning("RPi.GPIO not available, using mock mode")
                    self.mock = True
                except Exception as e:
                    logger.warning(f"GPIO initialization failed: {e}, using mock mode")
                    self.mock = True

    def open_gate(self):
        """Trigger gate pulse in background thread."""
        if self.pulse_thread and self.pulse_thread.is_alive():
            logger.warning("Gate pulse already in progress")
            return

        self.pulse_thread = threading.Thread(target=self._pulse, daemon=True)
        self.pulse_thread.start()

    def _pulse(self):
        """Send timed pulse to gate relay."""
        try:
            if self.mock:
                logger.info(f"[MOCK] Gate OPEN (pulse {self.duration}s)")
            elif self.serial:
                self.serial.write(b'OPEN\n')
                logger.info(f"Gate OPEN via serial (pulse {self.duration}s)")
            else:
                self.GPIO.output(self.pin, self.GPIO.HIGH)
                logger.info(f"Gate OPEN (pulse {self.duration}s)")

            self.is_open = True
            time.sleep(self.duration)

            if not self.mock:
                if self.serial:
                    self.serial.write(b'CLOSE\n')
                else:
                    self.GPIO.output(self.pin, self.GPIO.LOW)

            self.is_open = False
            logger.info("Gate CLOSED")

        except Exception as e:
            logger.error(f"Gate control error: {e}")
            # Drive pin/relay LOW on error to avoid leaving gate open
            try:
                if self.serial:
                    self.serial.write(b'CLOSE\n')
                elif not self.mock:
                    self.GPIO.output(self.pin, self.GPIO.LOW)
            except Exception:
                pass
            self.is_open = False

    def close_gate(self):
        """Manual gate close (override)."""
        try:
            if self.serial:
                self.serial.write(b'CLOSE\n')
            elif not self.mock:
                self.GPIO.output(self.pin, self.GPIO.LOW)
            self.is_open = False
            logger.info("Gate manually closed")
        except Exception as e:
            logger.error(f"Error closing gate: {e}")

    def cleanup(self):
        """Release resources."""
        try:
            if self.serial:
                self.serial.close()
            elif not self.mock:
                self.GPIO.cleanup(self.pin)
        except Exception as e:
            logger.error(f"Error cleaning up gate controller: {e}")

# ── main system ────────────────────────────────────────────────────────────
class GateControlSystem:
    def __init__(self, config_path: str = "config.json", db_path: str = "plates.db", mock_gpio: bool = False):
        self.db = DatabaseManager(db_path)
        self.feed_manager = FeedManager(config_path)
        self.detection_engine = DetectionEngine()
        self.sample_manager = SampleManager()

        config = self._load_config(config_path)
        gpio_config = config.get('gpio', {})

        self.gate_controller = GateController(
            gpio_pin=gpio_config.get('relay_pin', 17),
            pulse_duration_sec=gpio_config.get('pulse_duration_sec', 5),
            mock=mock_gpio,
            serial_port=gpio_config.get('serial_port', None),
            serial_baud=gpio_config.get('serial_baud', 9600)
        )
        self.running = False

    def _load_config(self, config_path: str) -> dict:
        """Load configuration."""
        try:
            with open(config_path, 'r') as f:
                return json.load(f)
        except:
            return {}

    def start(self):
        """Start the system."""
        logger.info("Starting Gate Control System...")
        self.feed_manager.start_all()
        self.running = True
        self._main_loop()

    def _main_loop(self):
        """Main control loop."""
        logger.info("Main loop started")

        while self.running:
            try:
                primary_frame, primary_id = self.feed_manager.get_primary_frame()

                if primary_frame is not None:
                    plate, confidence, annotated_img = self.detection_engine.detect_and_extract_plate(primary_frame, primary_id)

                    if plate is None or confidence < 0.5:
                        logger.warning("Primary feed: OCR failed or low confidence")
                        self.db.log_access("UNKNOWN", "PRIMARY", "OCR_FAILURE")
                    else:
                        car_data = self.db.search_by_plate(plate)
                        if car_data:
                            plate_type = car_data.get('plate_type', 'approved')
                            if plate_type.lower() in ('approved', 'vip'):
                                logger.info(f"PRIMARY: Plate authorized - {plate} ({plate_type})")
                                self.gate_controller.open_gate()
                                self.db.log_access(plate, "PRIMARY", "OPEN")
                            else:
                                logger.warning(f"PRIMARY: Plate not approved - {plate} ({plate_type})")
                                self.db.log_access(plate, "PRIMARY", f"DENIED_{plate_type.upper()}")
                                self.sample_manager.save_sample(plate, primary_frame, plate_type)
                        else:
                            logger.warning(f"PRIMARY: Unknown plate - {plate}")
                            self.db.log_access(plate, "PRIMARY", "DENIED")
                            self.sample_manager.save_sample(plate, primary_frame, "unapproved")

                else:
                    secondary_frame, secondary_id = self.feed_manager.get_secondary_frame()

                    if secondary_frame is not None:
                        plate, confidence, annotated_img = self.detection_engine.detect_and_extract_plate(secondary_frame, secondary_id)

                        if plate and confidence > 0.5:
                            car_data = self.db.search_by_plate(plate)
                            if car_data:
                                plate_type = car_data.get('plate_type', 'approved')
                                if plate_type.lower() in ('approved', 'vip'):
                                    logger.info(f"SECONDARY: Plate authorized - {plate} ({plate_type})")
                                    self.gate_controller.open_gate()
                                    self.db.log_access(plate, "SECONDARY", "OPEN")
                                else:
                                    logger.warning(f"SECONDARY: Plate not approved - {plate} ({plate_type})")
                                    self.db.log_access(plate, "SECONDARY", f"DENIED_{plate_type.upper()}")
                                    self.sample_manager.save_sample(plate, secondary_frame, plate_type)
                            else:
                                logger.warning(f"SECONDARY: Unknown plate - {plate}")
                                self.db.log_access(plate, "SECONDARY", "DENIED")
                                self.sample_manager.save_sample(plate, secondary_frame, "unapproved")

                time.sleep(0.5)

            except Exception as e:
                logger.error(f"Main loop error: {e}")
                time.sleep(1)

    def stop(self):
        """Stop the system."""
        logger.info("Stopping Gate Control System...")
        self.running = False
        self.feed_manager.stop_all()
        self.gate_controller.cleanup()

# ── entry point ────────────────────────────────────────────────────────────
if __name__ == "__main__":
    try:
        system = GateControlSystem(mock_gpio=True)
        system.start()
    except KeyboardInterrupt:
        logger.info("Interrupted by user")
        system.stop()
    except Exception as e:
        logger.error(f"Fatal error: {e}")
