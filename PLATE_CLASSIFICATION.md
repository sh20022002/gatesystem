# License Plate Classification System

## Overview

The system now includes advanced plate classification with support for multiple plate types (not just approved/denied). Each plate can be categorized as:

- **✅ Approved** - Allow gate to open
- **❌ Unapproved** - Deny gate, but log and collect samples
- **👑 VIP** - Priority/special classification
- **Custom Types** - Add your own categories

## Database Schema Updates

### New Fields

```sql
-- registered_plates table
plate_type TEXT DEFAULT 'approved'  -- Type classification

-- access_logs table
plate_type TEXT                     -- Logged plate type

-- plate_samples table (NEW)
id INTEGER PRIMARY KEY
plate TEXT UNIQUE NOT NULL
plate_type TEXT NOT NULL
sample_path TEXT NOT NULL
added_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
```

## Database Migration

The system automatically migrates existing databases:
1. Checks for `plate_type` column
2. Adds it if missing with default value 'approved'
3. No manual intervention required

## Using the Classification System

### Add Plate with Type

**Via Python:**
```python
from car import DatabaseManager

db = DatabaseManager('plates.db')

# Add approved plate
db.add_car(plate='ABC-1234', plate_type='approved', model='Toyota', owner='John')

# Add unapproved plate (for monitoring)
db.add_car(plate='XYZ-9999', plate_type='unapproved', model='Honda', owner='Jane')

# Add VIP plate
db.add_car(plate='VIP-0001', plate_type='vip', model='Mercedes', owner='CEO')
```

**Via Web UI:**
1. Navigate to `http://localhost:5000`
2. Click **"+ Add Plate"**
3. Select plate type from dropdown
4. Fill in vehicle details
5. Click **"Add"**

### Change Plate Type

**Via Python:**
```python
db.update_plate_type('ABC-1234', 'vip')
```

**Via Web UI:**
1. Find plate in the list
2. Click **"Change Type"** button
3. Select new type
4. Click **"Update"**

### Query Plates by Type

```python
from car import DatabaseManager

db = DatabaseManager('plates.db')

# Get all approved plates
approved = db.get_plates_by_type('approved')

# Get all unapproved plates
unapproved = db.get_plates_by_type('unapproved')

# Get list of all types in database
all_types = db.get_plate_types()
```

## Sample Management

### How Samples Work

The `SampleManager` automatically saves plate samples:

- **Approved plates**: Saved when gate opens
- **Unapproved plates**: Saved when gate is denied
- **Unknown plates**: Saved for later review

### Directory Structure

```
samples/
├── approved/
│   ├── ABC-1234_20250509_120530.jpg
│   ├── XYZ-5678_20250509_120615.jpg
│   └── ...
└── unapproved/
    ├── FAKE-0001_20250509_120645.jpg
    ├── INVALID-22_20250509_120750.jpg
    └── ...
```

### Access Samples

**Via Python:**
```python
from car import SampleManager

samples = SampleManager()

# Get all approved samples
approved_samples = samples.get_samples_for_type('approved')
# Returns: ['samples/approved/ABC-1234_*.jpg', ...]

# Get statistics
stats = samples.get_sample_stats()
# Returns: {'approved': 45, 'unapproved': 12, 'total': 57}
```

**Via Web UI:**
1. Dashboard shows thumbnail grid of samples
2. Organized by type (approved/unapproved)
3. Hover over image to see plate number

### Save Sample Manually

```python
import cv2
from car import DatabaseManager, SampleManager

db = DatabaseManager('plates.db')
samples = SampleManager()

# Load image
img = cv2.imread('captured_plate.jpg')

# Save as approved sample
samples.save_sample('ABC-1234', img, plate_type='approved')

# Also add to database
db.add_plate_sample('ABC-1234', 'approved', 'samples/approved/ABC-1234_20250509_120530.jpg')
```

## Gate Logic with Classification

### Decision Tree

```
Detection Phase:
├─ Plate detected
│  ├─ Plate in DB?
│  │  ├─ Type = "approved"   → ✅ OPEN GATE
│  │  ├─ Type = "vip"        → ✅ OPEN GATE (log as VIP)
│  │  ├─ Type = "unapproved" → ❌ DENY (save sample)
│  │  └─ (any other type)    → ⚠️ ALERT (log as custom type)
│  │
│  └─ Plate NOT in DB
│     ├─ Primary feed        → ❌ DENY (save unapproved sample)
│     └─ Secondary feed      → ❌ DENY (save unapproved sample)
│
└─ No plate detected          → ⚠️ ALERT (no action)
```

### Main Loop Behavior

**Primary Feed Processing:**
```python
if plate found:
    if plate in db:
        if type == 'approved': open_gate()
        elif type == 'unapproved': save_sample(type='unapproved')
    else:
        save_sample(type='unapproved')  # Unknown plate
```

**Secondary Feed Processing:**
Same logic, but used as fallback when primary is unavailable.

## Statistics & Reporting

### View Statistics

**Via Python:**
```python
db = DatabaseManager('plates.db')

# Count by type
approved = len(db.get_plates_by_type('approved'))
unapproved = len(db.get_plates_by_type('unapproved'))
vip = len(db.get_plates_by_type('vip'))

print(f"Approved: {approved}, Unapproved: {unapproved}, VIP: {vip}")
```

**Via Web UI:**
Dashboard → **"Plate Statistics"** section shows:
- Total plates
- Count by type
- Live-updated badges

### Access Logs with Types

```python
logs = db.get_access_logs(limit=100)

for log in logs:
    print(f"{log['timestamp']}: {log['plate']} ({log['plate_type']}) - {log['action']} ({log['source']})")
```

**Via Web UI:**
Bottom section shows recent logs with:
- Timestamp
- Plate number
- Plate type (color-coded badge)
- Source (PRIMARY/SECONDARY)
- Action (OPEN/DENIED/OCR_FAILURE/etc)

## Use Cases

### Case 1: Manage Blacklist

```python
db = DatabaseManager()

# Add known problem plates as "unapproved"
for blacklist_plate in ['STOLEN-1', 'FAKE-9999', 'EXPIRED-2023']:
    db.add_car(plate=blacklist_plate, plate_type='unapproved', owner='BLACKLIST')

# These will be logged with samples saved for review
```

### Case 2: VIP Access

```python
# Mark executive vehicles
db.update_plate_type('CEO-0001', 'vip')
db.update_plate_type('EXEC-1', 'vip')

# Log shows when VIPs accessed the gate
logs = db.get_access_logs()
vip_accesses = [log for log in logs if log['plate_type'] == 'vip']
```

### Case 3: Training Dataset

```python
samples = SampleManager()

# Collect samples for ML training
approved_samples = samples.get_samples_for_type('approved')
unapproved_samples = samples.get_samples_for_type('unapproved')

# Use for fine-tuning plate detection model
print(f"Training data ready: {len(approved_samples)} approved, {len(unapproved_samples)} unapproved")
```

## API Reference

### DatabaseManager Methods

```python
# Add car with type
add_car(plate, plate_type='approved', model='', year=0, owner='', address='')

# Search by plate
search_by_plate(plate) -> dict or None

# Query by type
get_plates_by_type(plate_type) -> list

# Update plate type
update_plate_type(plate, new_type) -> bool

# Get all unique types in database
get_plate_types() -> list

# Sample management
add_plate_sample(plate, plate_type, sample_path) -> bool
get_plate_samples(plate=None, plate_type=None) -> list

# Logging
log_access(plate, source, action)
get_access_logs(limit=100) -> list
```

### SampleManager Methods

```python
# Save sample image
save_sample(plate, image, plate_type='approved') -> str (path)

# Get samples by type
get_samples_for_type(plate_type='approved') -> list (paths)

# Statistics
get_sample_stats() -> dict {'approved': N, 'unapproved': N, 'total': N}
```

## Troubleshooting

### Samples Not Being Saved

**Issue**: No samples in `samples/` folder

**Solution**:
- Check permissions on `samples/` directory
- Verify samples folder exists: `mkdir -p samples/{approved,unapproved}`
- Check logs for errors: `tail -f gate_system.log`

### Plate Type Not Updating

**Issue**: `update_plate_type()` returns False

**Solution**:
- Verify plate exists in DB first
- Use uppercase plate format: `'ABC-1234'`
- Check database isn't locked: `lsof plates.db`

### Web UI Doesn't Show Plate Type

**Issue**: Plate type field appears blank

**Solution**:
- Refresh page (F5)
- Check browser console for errors
- Migrate existing database:
  ```python
  from car import DatabaseManager
  db = DatabaseManager('plates.db')
  db._migrate_existing_db()
  ```

## Extending Classification

### Add Custom Types

The system is flexible and supports any plate types:

```python
db = DatabaseManager()

# Custom types
db.add_car('GOV-001', plate_type='government', owner='State')
db.add_car('TAXI-001', plate_type='taxi', owner='Yellow Cab Co')
db.add_car('EMERG-01', plate_type='emergency', owner='Fire Dept')

# Query custom types
gov_plates = db.get_plates_by_type('government')
taxi_plates = db.get_plates_by_type('taxi')
```

Update gate logic to handle:
```python
if plate_type == 'emergency':
    gate_controller.open_gate()
elif plate_type == 'taxi':
    log_access_with_custom_rate()
```

---

**Sample Data Examples:**

```
Plate      | Type       | Owner        | Status
-----------|------------|--------------|------------------
ABC-1234   | approved   | John Doe     | Opens gate
XYZ-9999   | unapproved | Unknown      | Denied, samples saved
GOV-001    | government | State Dept   | Priority access
TAXI-001   | taxi       | Yellow Cab   | Logged separately
VIP-0001   | vip        | CEO          | Logged as VIP
FAKE-0001  | unapproved | Blacklist    | Always denied
```
