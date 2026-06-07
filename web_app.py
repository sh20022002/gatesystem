import json
import logging
import os
from flask import Flask, render_template_string, request, jsonify, send_file
from werkzeug.utils import secure_filename
from car import GateControlSystem, DatabaseManager

# ── flask setup ────────────────────────────────────────────────────────────
app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50MB max upload
logger = logging.getLogger(__name__)

# Global system instance (initialized in main)
system = None
db = None

UPLOAD_FOLDER = 'samples'
ALLOWED_EXTENSIONS = {'jpg', 'jpeg', 'png'}

# ── html templates ─────────────────────────────────────────────────────────
DASHBOARD_HTML = '''
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Gate Control System Dashboard</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.1.3/dist/css/bootstrap.min.css" rel="stylesheet">
    <style>
        body { background-color: #f5f5f5; }
        .card { box-shadow: 0 2px 4px rgba(0,0,0,0.1); margin-bottom: 20px; }
        .status-online { color: #28a745; font-weight: bold; }
        .status-offline { color: #dc3545; font-weight: bold; }
        .badge-approved { background-color: #28a745; }
        .badge-unapproved { background-color: #dc3545; }
        .badge-vip { background-color: #ffc107; }
        .btn-action { margin: 5px; }
        .sample-thumb { max-width: 100px; max-height: 100px; margin: 5px; }
    </style>
</head>
<body>
    <div class="container-fluid mt-5">
        <h1 class="mb-4">🚗 Gate Control System - Plate Classification</h1>

        <!-- Cameras Section -->
        <div class="row">
            <div class="col-md-6">
                <div class="card">
                    <div class="card-header bg-primary text-white">
                        <h5>📹 Cameras</h5>
                    </div>
                    <div class="card-body">
                        <div id="cameras-list"></div>
                        <button class="btn btn-success btn-sm mt-3" data-bs-toggle="modal" data-bs-target="#addCameraModal">+ Add Camera</button>
                    </div>
                </div>
            </div>

            <!-- Plate Statistics -->
            <div class="col-md-6">
                <div class="card">
                    <div class="card-header bg-info text-white">
                        <h5>📊 Plate Statistics</h5>
                    </div>
                    <div class="card-body">
                        <div id="plate-stats"></div>
                    </div>
                </div>
            </div>
        </div>

        <!-- License Plates Section -->
        <div class="card">
            <div class="card-header bg-success text-white">
                <h5>🔐 Registered Plates</h5>
            </div>
            <div class="card-body">
                <div id="plates-list" style="max-height: 500px; overflow-y: auto;"></div>
                <button class="btn btn-success btn-sm mt-3" data-bs-toggle="modal" data-bs-target="#addPlateModal">+ Add Plate</button>
            </div>
        </div>

        <!-- Sample Manager -->
        <div class="row mt-4">
            <div class="col-md-6">
                <div class="card">
                    <div class="card-header bg-warning text-dark">
                        <h5>✅ Approved Samples</h5>
                    </div>
                    <div class="card-body">
                        <div id="approved-samples" style="max-height: 300px; overflow-y: auto;"></div>
                    </div>
                </div>
            </div>
            <div class="col-md-6">
                <div class="card">
                    <div class="card-header bg-danger text-white">
                        <h5>❌ Unapproved Samples</h5>
                    </div>
                    <div class="card-body">
                        <div id="unapproved-samples" style="max-height: 300px; overflow-y: auto;"></div>
                    </div>
                </div>
            </div>
        </div>

        <!-- Gate Control & Logs -->
        <div class="row mt-4">
            <div class="col-md-6">
                <div class="card">
                    <div class="card-header bg-secondary">
                        <h5>🚪 Gate Control</h5>
                    </div>
                    <div class="card-body text-center">
                        <button class="btn btn-danger btn-lg" onclick="testGate()">Test Gate Pulse</button>
                        <p class="mt-3 text-muted">Sends 5-second pulse to relay</p>
                    </div>
                </div>
            </div>

            <div class="col-md-6">
                <div class="card">
                    <div class="card-header bg-info text-white">
                        <h5>ℹ️ System Status</h5>
                    </div>
                    <div class="card-body">
                        <p><strong>Database:</strong> <span id="db-status" class="status-online">Ready</span></p>
                        <button class="btn btn-info btn-sm" onclick="refreshStatus()">Refresh</button>
                    </div>
                </div>
            </div>
        </div>

        <!-- Recent Logs -->
        <div class="card mt-4">
            <div class="card-header bg-dark text-white">
                <h5>📋 Recent Access Logs</h5>
            </div>
            <div class="card-body">
                <div id="logs-list" style="max-height: 400px; overflow-y: auto;"></div>
            </div>
        </div>
    </div>

    <!-- Add Camera Modal -->
    <div class="modal fade" id="addCameraModal">
        <div class="modal-dialog">
            <div class="modal-content">
                <div class="modal-header">
                    <h5>Add Camera</h5>
                    <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
                </div>
                <div class="modal-body">
                    <div class="mb-3">
                        <label>Camera Name:</label>
                        <input type="text" id="cam-name" class="form-control" placeholder="e.g., Main Entrance">
                    </div>
                    <div class="mb-3">
                        <label>RTSP URL:</label>
                        <input type="text" id="cam-url" class="form-control" placeholder="rtsp://192.168.1.100:554/stream">
                    </div>
                    <div class="mb-3">
                        <label>Priority:</label>
                        <select id="cam-priority" class="form-control">
                            <option value="1">1 (Primary)</option>
                            <option value="2">2 (Secondary)</option>
                        </select>
                    </div>
                </div>
                <div class="modal-footer">
                    <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Cancel</button>
                    <button type="button" class="btn btn-primary" onclick="addCamera()">Add</button>
                </div>
            </div>
        </div>
    </div>

    <!-- Add Plate Modal -->
    <div class="modal fade" id="addPlateModal">
        <div class="modal-dialog">
            <div class="modal-content">
                <div class="modal-header">
                    <h5>Add License Plate</h5>
                    <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
                </div>
                <div class="modal-body">
                    <div class="mb-3">
                        <label>License Plate:</label>
                        <input type="text" id="plate-number" class="form-control" placeholder="ABC-1234" style="text-transform: uppercase;">
                    </div>
                    <div class="mb-3">
                        <label>Plate Type:</label>
                        <select id="plate-type" class="form-control">
                            <option value="approved">✅ Approved</option>
                            <option value="unapproved">❌ Unapproved</option>
                            <option value="vip">👑 VIP</option>
                        </select>
                    </div>
                    <div class="mb-3">
                        <label>Car Model:</label>
                        <input type="text" id="plate-model" class="form-control" placeholder="Toyota Camry">
                    </div>
                    <div class="mb-3">
                        <label>Year:</label>
                        <input type="number" id="plate-year" class="form-control" placeholder="2020">
                    </div>
                    <div class="mb-3">
                        <label>Owner:</label>
                        <input type="text" id="plate-owner" class="form-control" placeholder="John Doe">
                    </div>
                    <div class="mb-3">
                        <label>Address:</label>
                        <input type="text" id="plate-address" class="form-control" placeholder="123 Main St">
                    </div>
                </div>
                <div class="modal-footer">
                    <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Cancel</button>
                    <button type="button" class="btn btn-primary" onclick="addPlate()">Add</button>
                </div>
            </div>
        </div>
    </div>

    <!-- Update Plate Type Modal -->
    <div class="modal fade" id="updatePlateTypeModal">
        <div class="modal-dialog">
            <div class="modal-content">
                <div class="modal-header">
                    <h5>Update Plate Type</h5>
                    <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
                </div>
                <div class="modal-body">
                    <p><strong>Plate:</strong> <span id="modal-plate-number"></span></p>
                    <div class="mb-3">
                        <label>New Type:</label>
                        <select id="modal-plate-type" class="form-control">
                            <option value="approved">✅ Approved</option>
                            <option value="unapproved">❌ Unapproved</option>
                            <option value="vip">👑 VIP</option>
                        </select>
                    </div>
                </div>
                <div class="modal-footer">
                    <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Cancel</button>
                    <button type="button" class="btn btn-primary" onclick="updatePlateType()">Update</button>
                </div>
            </div>
        </div>
    </div>

    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.1.3/dist/js/bootstrap.bundle.min.js"></script>
    <script>
        let currentEditingPlate = null;

        function getPlateTypeBadge(type) {
            const badges = {
                'approved': '<span class="badge badge-approved">✅ Approved</span>',
                'unapproved': '<span class="badge badge-unapproved">❌ Unapproved</span>',
                'vip': '<span class="badge badge-vip">👑 VIP</span>'
            };
            return badges[type.toLowerCase()] || '<span class="badge bg-secondary">Unknown</span>';
        }

        function loadCameras() {
            fetch('/api/cameras')
                .then(r => r.json())
                .then(data => {
                    let html = '';
                    data.forEach(cam => {
                        let status = cam.connected ? '<span class="status-online">Online</span>' : '<span class="status-offline">Offline</span>';
                        html += `
                            <div class="alert alert-info">
                                <strong>${cam.name}</strong> (Priority ${cam.priority}) - ${status}
                                <button class="btn btn-sm btn-danger float-end" onclick="removeCamera(${cam.priority})">Remove</button>
                            </div>
                        `;
                    });
                    document.getElementById('cameras-list').innerHTML = html || '<p class="text-muted">No cameras configured</p>';
                })
                .catch(e => console.error(e));
        }

        function loadPlates() {
            fetch('/api/plates')
                .then(r => r.json())
                .then(data => {
                    let html = '<table class="table table-sm">';
                    data.forEach(plate => {
                        html += `
                            <tr>
                                <td><strong>${plate.plate}</strong></td>
                                <td>${plate.owner || '-'}</td>
                                <td>${getPlateTypeBadge(plate.plate_type)}</td>
                                <td>
                                    <button class="btn btn-sm btn-warning" onclick="openUpdatePlateType('${plate.plate}', '${plate.plate_type}')">Change Type</button>
                                    <button class="btn btn-sm btn-danger" onclick="removePlate('${plate.plate}')">Remove</button>
                                </td>
                            </tr>
                        `;
                    });
                    html += '</table>';
                    document.getElementById('plates-list').innerHTML = html || '<p class="text-muted">No plates registered</p>';
                })
                .catch(e => console.error(e));
        }

        function loadSamples() {
            fetch('/api/samples?type=approved')
                .then(r => r.json())
                .then(data => {
                    let html = '<div style="display: flex; flex-wrap: wrap;">';
                    data.forEach(sample => {
                        html += `<img src="${sample.path}" class="sample-thumb" title="${sample.plate}">`;
                    });
                    html += '</div>';
                    document.getElementById('approved-samples').innerHTML = html || '<p class="text-muted">No approved samples</p>';
                })
                .catch(e => console.error(e));

            fetch('/api/samples?type=unapproved')
                .then(r => r.json())
                .then(data => {
                    let html = '<div style="display: flex; flex-wrap: wrap;">';
                    data.forEach(sample => {
                        html += `<img src="${sample.path}" class="sample-thumb" title="${sample.plate}">`;
                    });
                    html += '</div>';
                    document.getElementById('unapproved-samples').innerHTML = html || '<p class="text-muted">No unapproved samples</p>';
                })
                .catch(e => console.error(e));
        }

        function loadStats() {
            fetch('/api/plate-stats')
                .then(r => r.json())
                .then(data => {
                    let html = `
                        <p><strong>Total Plates:</strong> ${data.total}</p>
                        <p><strong>Approved:</strong> <span class="badge badge-approved">${data.approved}</span></p>
                        <p><strong>Unapproved:</strong> <span class="badge badge-unapproved">${data.unapproved}</span></p>
                        <p><strong>VIP:</strong> <span class="badge badge-vip">${data.vip}</span></p>
                    `;
                    document.getElementById('plate-stats').innerHTML = html;
                })
                .catch(e => console.error(e));
        }

        function loadLogs() {
            fetch('/api/logs')
                .then(r => r.json())
                .then(data => {
                    let html = '<table class="table table-sm">';
                    data.slice(0, 20).forEach(log => {
                        let actionBg = log.action === 'OPEN' ? 'success' : log.action === 'DENIED' ? 'danger' : 'warning';
                        html += `
                            <tr>
                                <td>${log.timestamp}</td>
                                <td><strong>${log.plate}</strong></td>
                                <td>${getPlateTypeBadge(log.plate_type)}</td>
                                <td>${log.source}</td>
                                <td><span class="badge bg-${actionBg}">${log.action}</span></td>
                            </tr>
                        `;
                    });
                    html += '</table>';
                    document.getElementById('logs-list').innerHTML = html || '<p class="text-muted">No logs yet</p>';
                })
                .catch(e => console.error(e));
        }

        function addCamera() {
            const data = {
                name: document.getElementById('cam-name').value,
                url: document.getElementById('cam-url').value,
                priority: parseInt(document.getElementById('cam-priority').value)
            };
            fetch('/api/camera/add', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data) })
                .then(r => r.json())
                .then(data => { alert(data.message); loadCameras(); bootstrap.Modal.getInstance(document.getElementById('addCameraModal')).hide(); })
                .catch(e => alert('Error: ' + e));
        }

        function removeCamera(priority) {
            if (confirm('Remove this camera?')) {
                fetch(`/api/camera/remove?priority=${priority}`, { method: 'POST' })
                    .then(r => r.json())
                    .then(data => { alert(data.message); loadCameras(); })
                    .catch(e => alert('Error: ' + e));
            }
        }

        function addPlate() {
            const data = {
                plate: document.getElementById('plate-number').value.toUpperCase(),
                plate_type: document.getElementById('plate-type').value,
                model: document.getElementById('plate-model').value,
                year: parseInt(document.getElementById('plate-year').value) || 0,
                owner: document.getElementById('plate-owner').value,
                address: document.getElementById('plate-address').value
            };
            fetch('/api/plate/add', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data) })
                .then(r => r.json())
                .then(data => { alert(data.message); loadPlates(); loadStats(); bootstrap.Modal.getInstance(document.getElementById('addPlateModal')).hide(); })
                .catch(e => alert('Error: ' + e));
        }

        function removePlate(plate) {
            if (confirm(`Remove plate ${plate}?`)) {
                fetch(`/api/plate/remove?plate=${plate}`, { method: 'POST' })
                    .then(r => r.json())
                    .then(data => { alert(data.message); loadPlates(); loadStats(); })
                    .catch(e => alert('Error: ' + e));
            }
        }

        function openUpdatePlateType(plate, currentType) {
            currentEditingPlate = plate;
            document.getElementById('modal-plate-number').textContent = plate;
            document.getElementById('modal-plate-type').value = currentType.toLowerCase();
            bootstrap.Modal.getOrCreateInstance(document.getElementById('updatePlateTypeModal')).show();
        }

        function updatePlateType() {
            const newType = document.getElementById('modal-plate-type').value;
            const data = {plate: currentEditingPlate, plate_type: newType};
            fetch('/api/plate/update-type', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data) })
                .then(r => r.json())
                .then(data => { alert(data.message); loadPlates(); loadStats(); loadLogs(); bootstrap.Modal.getInstance(document.getElementById('updatePlateTypeModal')).hide(); })
                .catch(e => alert('Error: ' + e));
        }

        function testGate() {
            fetch('/api/gate/test', { method: 'POST' })
                .then(r => r.json())
                .then(data => alert(data.message))
                .catch(e => alert('Error: ' + e));
        }

        function refreshStatus() {
            loadCameras();
            loadPlates();
            loadSamples();
            loadStats();
            loadLogs();
        }

        // Load on startup
        document.addEventListener('DOMContentLoaded', () => {
            refreshStatus();
            setInterval(refreshStatus, 15000);
        });
    </script>
</body>
</html>
'''

# ── routes ─────────────────────────────────────────────────────────────────
@app.route('/')
def dashboard():
    return render_template_string(DASHBOARD_HTML)

@app.route('/api/cameras', methods=['GET'])
def get_cameras():
    """Get list of configured cameras with status."""
    cameras = []
    try:
        with open('config.json', 'r') as f:
            config = json.load(f)
        for cam_config in config.get('cameras', []):
            cameras.append({
                'name': cam_config.get('name', 'Camera'),
                'url': cam_config['url'],
                'priority': cam_config['priority'],
                'connected': system.feed_manager.feeds[cam_config['priority']].is_connected()
                    if cam_config['priority'] in system.feed_manager.feeds else False
            })
    except Exception as e:
        logger.error(f"Error getting cameras: {e}")
    return jsonify(cameras)

@app.route('/api/camera/add', methods=['POST'])
def add_camera():
    """Add new camera to configuration."""
    try:
        data = request.json
        system.feed_manager.add_feed(data['url'], data['priority'], data['name'])

        with open('config.json', 'r') as f:
            config = json.load(f)

        config['cameras'] = [
            c for c in config['cameras'] if c['priority'] != data['priority']
        ]
        config['cameras'].append({
            'name': data['name'],
            'url': data['url'],
            'priority': data['priority']
        })

        with open('config.json', 'w') as f:
            json.dump(config, f, indent=2)

        logger.info(f"Added camera: {data['name']}")
        return jsonify({'message': f"Camera '{data['name']}' added successfully"}), 200
    except Exception as e:
        logger.error(f"Error adding camera: {e}")
        return jsonify({'error': str(e)}), 400

@app.route('/api/camera/remove', methods=['POST'])
def remove_camera():
    """Remove camera from configuration."""
    try:
        priority = request.args.get('priority', type=int)
        if priority in system.feed_manager.feeds:
            system.feed_manager.feeds[priority].stop()
            del system.feed_manager.feeds[priority]

        with open('config.json', 'r') as f:
            config = json.load(f)
        config['cameras'] = [c for c in config['cameras'] if c['priority'] != priority]
        with open('config.json', 'w') as f:
            json.dump(config, f, indent=2)

        logger.info(f"Removed camera priority {priority}")
        return jsonify({'message': f"Camera removed"}), 200
    except Exception as e:
        logger.error(f"Error removing camera: {e}")
        return jsonify({'error': str(e)}), 400

@app.route('/api/plates', methods=['GET'])
def get_plates():
    """Get all registered license plates."""
    plates = system.db.list_all_plates()
    return jsonify(plates)

@app.route('/api/plate/add', methods=['POST'])
def add_plate():
    """Add new license plate to whitelist."""
    try:
        data = request.json
        success = system.db.add_car(
            plate=data['plate'],
            plate_type=data.get('plate_type', 'approved'),
            model=data.get('model', ''),
            year=data.get('year', 0),
            owner=data.get('owner', ''),
            address=data.get('address', '')
        )
        if success:
            return jsonify({'message': f"Plate {data['plate']} added as {data.get('plate_type', 'approved')}"}), 200
        else:
            return jsonify({'error': 'Plate already exists'}), 400
    except Exception as e:
        logger.error(f"Error adding plate: {e}")
        return jsonify({'error': str(e)}), 400

@app.route('/api/plate/remove', methods=['POST'])
def remove_plate():
    """Remove license plate from whitelist."""
    try:
        plate = request.args.get('plate')
        system.db.remove_plate(plate)
        return jsonify({'message': f"Plate {plate} removed"}), 200
    except Exception as e:
        logger.error(f"Error removing plate: {e}")
        return jsonify({'error': str(e)}), 400

@app.route('/api/plate/update-type', methods=['POST'])
def update_plate_type():
    """Update plate type (approved, unapproved, vip, etc)."""
    try:
        data = request.json
        success = system.db.update_plate_type(data['plate'], data['plate_type'])
        if success:
            return jsonify({'message': f"Plate {data['plate']} updated to {data['plate_type']}"}), 200
        else:
            return jsonify({'error': 'Failed to update plate'}), 400
    except Exception as e:
        logger.error(f"Error updating plate type: {e}")
        return jsonify({'error': str(e)}), 400

@app.route('/api/plate-stats', methods=['GET'])
def get_plate_stats():
    """Get plate statistics by type."""
    try:
        approved = len(system.db.get_plates_by_type('approved'))
        unapproved = len(system.db.get_plates_by_type('unapproved'))
        vip = len(system.db.get_plates_by_type('vip'))
        total = approved + unapproved + vip
        return jsonify({
            'approved': approved,
            'unapproved': unapproved,
            'vip': vip,
            'total': total
        }), 200
    except Exception as e:
        logger.error(f"Error getting stats: {e}")
        return jsonify({'error': str(e)}), 400

@app.route('/api/samples', methods=['GET'])
def get_samples():
    """Get sample images by type."""
    try:
        plate_type = request.args.get('type', 'approved')
        samples = system.sample_manager.get_samples_for_type(plate_type)
        sample_list = []
        for sample_path in samples:
            if os.path.exists(sample_path):
                sample_list.append({'path': f'/sample/{sample_path}', 'plate': os.path.basename(sample_path)})
        return jsonify(sample_list), 200
    except Exception as e:
        logger.error(f"Error getting samples: {e}")
        return jsonify({'error': str(e)}), 400

@app.route('/sample/<path:filepath>', methods=['GET'])
def serve_sample(filepath):
    """Serve sample images."""
    try:
        if os.path.exists(filepath):
            return send_file(filepath, mimetype='image/jpeg')
        return jsonify({'error': 'File not found'}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/logs', methods=['GET'])
def get_logs():
    """Get access logs."""
    limit = request.args.get('limit', 100, type=int)
    logs = system.db.get_access_logs(limit)
    return jsonify(logs)

@app.route('/api/gate/test', methods=['POST'])
def test_gate():
    """Test gate pulse."""
    try:
        system.gate_controller.open_gate()
        logger.info("Gate test triggered via web UI")
        return jsonify({'message': 'Gate pulse sent (5 seconds)'}), 200
    except Exception as e:
        logger.error(f"Error testing gate: {e}")
        return jsonify({'error': str(e)}), 400

# ── entry point ────────────────────────────────────────────────────────────
if __name__ == '__main__':
    import threading
    from car import GateControlSystem

    system = GateControlSystem(mock_gpio=True)

    # Start gate system in background thread
    system_thread = threading.Thread(target=system.start, daemon=True)
    system_thread.start()

    # Run Flask web server
    app.run(host='0.0.0.0', port=5000, debug=False)
