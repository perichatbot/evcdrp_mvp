from flask import Flask, render_template, request, redirect, url_for, session
import sqlite3
import pandas as pd
from io import StringIO
from sklearn.cluster import KMeans
import numpy as np
from geopy.distance import great_circle 
import os 
import urllib.parse 

# --- Application Setup ---
app = Flask(__name__)
app.secret_key = 'ev_delivery_secret_key' 
DATABASE = 'delivery_data.db'
ADMIN_PASSWORD = '123'

# Placeholder Lat/Lon for Hub (Bengaluru coordinates used for simulation)
HUB_LAT = 12.9716 
HUB_LON = 77.5946

# --- Database Connection ---
def get_db_connection():
    conn = sqlite3.connect(DATABASE)
    # Set row factory to sqlite3.Row for dictionary-like access
    conn.row_factory = sqlite3.Row 
    return conn

# --- Route Optimization Functions ---
def calculate_distance(lat1, lon1, lat2, lon2):
    """Calculates distance between two points in kilometers using the Great Circle formula."""
    return great_circle((lat1, lon1), (lat2, lon2)).km

def optimize_delivery_sequence(start_coord, orders_coords):
    """Uses the Nearest Neighbor Heuristic (a simple TSP approach) to find a delivery sequence."""
    
    all_points = [start_coord] + orders_coords
    current_index = 0
    visited_indices = {0}
    sequence_indices = [0] 
    
    while len(visited_indices) < len(all_points):
        current_coord = all_points[current_index]
        min_dist = float('inf')
        nearest_index = -1
        
        for next_index in range(len(all_points)):
            if next_index not in visited_indices:
                next_coord = all_points[next_index]
                dist = calculate_distance(current_coord[0], current_coord[1], next_coord[0], next_coord[1])
                
                if dist < min_dist:
                    min_dist = dist
                    nearest_index = next_index
        
        if nearest_index != -1:
            visited_indices.add(nearest_index)
            sequence_indices.append(nearest_index)
            current_index = nearest_index
        else:
            break
            
    # Returns the indices relative to the original `orders_coords` list (excluding the Hub index 0)
    return [idx - 1 for idx in sequence_indices if idx != 0]

# --- Page 1: Login Selection ---
@app.route('/')
def login_select():
    return render_template('page1_login_select.html')

# --- Page 2: Admin Login ---
@app.route('/admin_login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        hub_name = request.form.get('hub_name')
        location = request.form.get('location')
        password = request.form.get('password')
        
        if password == ADMIN_PASSWORD:
            conn = get_db_connection()
            admin = conn.execute('SELECT * FROM admins WHERE hub_name = ? AND location = ?',
                                 (hub_name, location)).fetchone()
            
            if admin:
                conn.close()
                session.clear()
                session['logged_in'] = True
                session['user_type'] = 'admin'
                return redirect(url_for('admin_dashboard'))
            else:
                try:
                    conn.execute('INSERT INTO admins (hub_name, location, password) VALUES (?, ?, ?)',
                                 (hub_name, location, ADMIN_PASSWORD))
                    
                    conn.execute('UPDATE vehicles SET hub_latitude = ?, hub_longitude = ? WHERE hub_name = ?',
                                 (HUB_LAT, HUB_LON, hub_name))
                    
                    conn.commit()
                    conn.close()
                    
                    session.clear()
                    session['logged_in'] = True
                    session['user_type'] = 'admin'
                    return redirect(url_for('admin_dashboard'))

                except sqlite3.IntegrityError:
                    conn.close()
                    return render_template('page2_admin_login.html', error="Hub Name already registered! Please check location.")
                except Exception as e:
                    conn.close()
                    return render_template('page2_admin_login.html', error=f"Database error during registration: {e}")

        return render_template('page2_admin_login.html', error="Invalid Password. Password must be 123.")
    
    return render_template('page2_admin_login.html')

# --- Page 3: Partner Login ---
@app.route('/partner_login', methods=['GET', 'POST'])
def partner_login():
    if request.method == 'POST':
        vehicle_number = request.form.get('vehicle_number')
        conn = get_db_connection()
        vehicle = conn.execute('SELECT * FROM vehicles WHERE vehicle_number = ?',
                               (vehicle_number,)).fetchone()
        conn.close()
        
        if vehicle:
            session.clear()
            session['logged_in'] = True
            session['user_type'] = 'partner'
            session['vehicle_number'] = vehicle_number
            return redirect(url_for('partner_orders')) 
        
        return render_template('page3_partner_login.html', error="Vehicle not registered or invalid number.")
    return render_template('page3_partner_login.html')

# --- Logout ---
@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login_select'))

# --- Page 4: Admin Dashboard ---
@app.route('/admin_dashboard')
def admin_dashboard():
    if not session.get('logged_in') or session.get('user_type') != 'admin':
        return redirect(url_for('login_select'))
    
    active_tab = request.args.get('active_tab', 'dashboard')
    
    conn = get_db_connection()
    vehicles = conn.execute('SELECT vehicle_number, brand, model, battery_range, hub_name FROM vehicles').fetchall()
    orders = conn.execute('SELECT id, assigned_vehicle, status FROM orders').fetchall()
    conn.close()
    
    return render_template('page4_admin_dashboard.html', 
                           vehicles=vehicles, 
                           orders=orders,
                           active_tab=active_tab)

@app.route('/assign_orders', methods=['GET', 'POST'])
def assign_orders_page():
    if not session.get('logged_in') or session.get('user_type') != 'admin':
        return redirect(url_for('login_select'))
    
    conn = get_db_connection()
    vehicles = conn.execute("SELECT vehicle_number FROM vehicles").fetchall()
    conn.close()
    
    if request.method == 'POST':
        if 'file' not in request.files:
            return redirect(url_for('admin_dashboard'))
        
        file = request.files['file']
        if file.filename == '' or not file.filename.endswith('.csv'):
            return redirect(url_for('admin_dashboard'))

        data = file.read().decode('utf-8')
        df = pd.read_csv(StringIO(data))
        
        required_cols = ['customer_name', 'address', 'latitude', 'longitude', 'load_kg']
        if not all(col in df.columns for col in required_cols):
            return redirect(url_for('admin_dashboard', error="CSV must contain: customer_name, address, latitude, longitude, load_kg"))

        conn = get_db_connection()
        try:
            for index, row in df.iterrows():
                conn.execute(
                    'INSERT INTO orders (customer_name, address, latitude, longitude, load_kg) VALUES (?, ?, ?, ?, ?)',
                    (row['customer_name'], row['address'], row['latitude'], row['longitude'], row['load_kg'])
                )
            conn.commit()
        except Exception as e:
             conn.close()
             return redirect(url_for('admin_dashboard', error=f"Error inserting data: {e}")) 

        orders_data = conn.execute("SELECT id, latitude, longitude FROM orders WHERE assigned_vehicle IS NULL").fetchall()
        vehicles_data = conn.execute("SELECT vehicle_number FROM vehicles WHERE is_available = TRUE").fetchall()
        
        num_orders = len(orders_data)
        num_vehicles = len(vehicles_data)
        
        if num_orders > 0 and num_vehicles > 0:
            order_ids = [row['id'] for row in orders_data]
            coords = np.array([[row['latitude'], row['longitude']] for row in orders_data])
            vehicle_numbers = [row['vehicle_number'] for row in vehicles_data]
            
            n_clusters = min(num_vehicles, num_orders)

            if n_clusters > 0:
                # n_init='auto' handles the deprecation warning
                kmeans = KMeans(n_clusters=n_clusters, random_state=42, n_init='auto').fit(coords) 
                assignments = kmeans.labels_ 

                for i in range(num_orders):
                    order_id = order_ids[i]
                    cluster_label = assignments[i]
                    assigned_vehicle = vehicle_numbers[cluster_label % num_vehicles] 
                    
                    conn.execute("UPDATE orders SET assigned_vehicle = ? WHERE id = ?", 
                                 (assigned_vehicle, order_id))
            
            conn.commit()
        
        conn.close()
        return redirect(url_for('admin_dashboard'))
        
    return render_template('page4_admin_dashboard.html', active_tab='assign', vehicles=vehicles)

# --- Page 5: New Vehicle Registration ---
@app.route('/new_vehicle_register', methods=['GET', 'POST'])
def new_vehicle_register():
    if not session.get('logged_in') or session.get('user_type') != 'admin':
        return redirect(url_for('login_select'))
        
    if request.method == 'POST':
        try:
            vehicle_number = request.form['vehicle_number']
            brand = request.form['brand']
            model = request.form['model']
            battery_range = request.form['battery_range']
            year = request.form['year_of_manufaturing']
            hub_name = request.form['hub_name']
            
            conn = get_db_connection()
            conn.execute(
                'INSERT INTO vehicles (vehicle_number, brand, model, battery_range, year_of_manufaturing, hub_name, hub_latitude, hub_longitude) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                (vehicle_number, brand, model, battery_range, year, hub_name, HUB_LAT, HUB_LON)
            )
            conn.commit()
            conn.close()
            return redirect(url_for('admin_dashboard'))
        except sqlite3.IntegrityError:
            return render_template('page5_register_new_vehicle.html', error="Vehicle number already exists!")
        except Exception as e:
            return render_template('page5_register_new_vehicle.html', error=f"An error occurred: {e}")
            
    return render_template('page5_register_new_vehicle.html')

# --- Page 6: Partner Orders (Assigned list) ---
@app.route('/partner_orders')
def partner_orders():
    if not session.get('logged_in') or session.get('user_type') != 'partner':
        return redirect(url_for('login_select'))

    vehicle_number = session.get('vehicle_number')
    conn = get_db_connection()
    
    assigned_orders = conn.execute('SELECT * FROM orders WHERE assigned_vehicle = ? AND status = "Pending" ORDER BY sequence_order ASC', 
                                   (vehicle_number,)).fetchall()
    
    # Fetch Hub name for display
    vehicle = conn.execute('SELECT hub_name FROM vehicles WHERE vehicle_number = ?', (vehicle_number,)).fetchone()
    hub_name = vehicle['hub_name'] if vehicle else 'HUB'
    
    conn.close()
    
    return render_template('page6_partner_orders.html', 
                           vehicle_number=vehicle_number, 
                           orders=assigned_orders,
                           hub_name=hub_name)

# --- Page 7: Optimize Route Input ---
@app.route('/optimize_route', methods=['GET', 'POST'])
def optimize_route():
    if not session.get('logged_in') or session.get('user_type') != 'partner':
        return redirect(url_for('login_select'))

    vehicle_number = session.get('vehicle_number')
    conn = get_db_connection()
    
    vehicle = conn.execute('SELECT * FROM vehicles WHERE vehicle_number = ?', (vehicle_number,)).fetchone()
    orders = conn.execute('SELECT id, latitude, longitude, load_kg FROM orders WHERE assigned_vehicle = ? AND status = "Pending"', 
                           (vehicle_number,)).fetchall()
    conn.close()

    if not orders:
         return render_template('page7_optimize_route.html', error="No pending orders to optimize.")
         
    if request.method == 'POST':
        try:
            current_battery = float(request.form['current_battery'])
            load_kg = float(request.form['load_kg'])
            temperature = float(request.form['temperature'])
            ride_mode = request.form['ride_mode']
        except ValueError:
            return render_template('page7_optimize_route.html', error="Invalid input for numbers.")

        # Optimization Logic
        # Hub is the starting point
        start_coord = (vehicle['hub_latitude'], vehicle['hub_longitude'])
        orders_coords = [(order['latitude'], order['longitude']) for order in orders]
        order_ids = [order['id'] for order in orders] 
        
        optimized_order_indices = optimize_delivery_sequence(start_coord, orders_coords)
        
        # Update Database with Sequence and Calculate Total Distance
        conn = get_db_connection()
        total_distance = 0
        session_order_ids = [] # List to store sequenced IDs for session
        
        for seq_index, original_order_list_index in enumerate(optimized_order_indices):
            order_id = order_ids[original_order_list_index]
            session_order_ids.append(order_id)
            
            if seq_index == 0:
                prev_coord = start_coord
            else:
                prev_order_index = optimized_order_indices[seq_index - 1]
                prev_coord = orders_coords[prev_order_index]
            
            current_coord = orders_coords[original_order_list_index]
            
            total_distance += calculate_distance(prev_coord[0], prev_coord[1], current_coord[0], current_coord[1])
            
            conn.execute("UPDATE orders SET sequence_order = ? WHERE id = ?", (seq_index + 1, order_id))
            
        conn.commit()
        conn.close()
        
        # Store calculated route data in session for Page 8
        session['route_data'] = {
            'total_distance': round(total_distance, 2),
            'start_coord': start_coord,
            # Store coordinates in the optimized sequence
            'orders_coords': [orders_coords[i] for i in optimized_order_indices], 
            'order_ids': session_order_ids, # Use the correctly sequenced IDs
            'vehicle_input': {
                'battery': current_battery,
                'load': load_kg,
                'mode': ride_mode
            }
        }
        
        return redirect(url_for('map_visual'))

    return render_template('page7_optimize_route.html', vehicle=vehicle)


# --- Page 8: Full Map Visual (CRITICAL FIXES INCLUDED) ---
@app.route('/map_visual')
def map_visual():
    if not session.get('logged_in') or session.get('user_type') != 'partner':
        return redirect(url_for('login_select'))
    
    route_data = session.get('route_data')
    if not route_data:
        return redirect(url_for('optimize_route'))

    conn = get_db_connection()
    vehicle_number = session.get('vehicle_number')
    
    # Fetch vehicle data (We only need vehicle_number and hub_name from the vehicles table)
    vehicle = conn.execute('SELECT vehicle_number, hub_name FROM vehicles WHERE vehicle_number = ?', (vehicle_number,)).fetchone()
    
    # --- FIX 1: Safely retrieve necessary data using .get() ---
    start_point = route_data.get('start_coord') 
    ordered_coords = route_data.get('orders_coords', [])
    order_ids = route_data.get('order_ids', [])
    
    # --- FIX 2: Retrieve Hub Location from Admins table (The source of the missing 'location' key) ---
    hub_location = None
    if vehicle and vehicle['hub_name']:
        # Query the admins table where 'location' is stored
        admin = conn.execute('SELECT location FROM admins WHERE hub_name = ?', (vehicle['hub_name'],)).fetchone()
        if admin:
            hub_location = admin['location']
    
    if not start_point or not order_ids:
        conn.close()
        return render_template('page8_map_visual.html', 
                           route_coords=[],
                           ordered_orders=[],
                           total_distance=route_data.get('total_distance', 0),
                           route_links=[],
                           error="No starting point or orders found in session data.")
                           
    # Prepare list for SQL query
    id_string = ','.join(map(str, order_ids))

    # Fetch orders data in the correct sequence order
    ordered_orders_raw = conn.execute(
        'SELECT id, customer_name, address, latitude, longitude, sequence_order FROM orders WHERE id IN ({}) ORDER BY sequence_order ASC'.format(
            id_string
        )
    ).fetchall()
    conn.close()
    
    ordered_orders = [dict(row) for row in ordered_orders_raw]
    
    # 2. Coordinates for Leaflet map drawing (Hub + all stops in sequence)
    full_route_coords = [list(start_point)] + [list(coord) for coord in ordered_coords]
    
    
    # 3. Logic: Generate Segmented Google Maps Navigation Links
    
    STOPS_PER_SEGMENT = 9 
    route_links = []
    total_stops = len(ordered_orders)
    
    # --- FIX 3: Construct hub_address using the retrieved hub_location variable ---
    if vehicle and hub_location:
        hub_address = f"{vehicle['hub_name']}, {hub_location}" 
    else:
        # Fallback to coordinates if hub name or location is missing
        hub_address = f"{start_point[0]},{start_point[1]}" 

    for i in range(0, total_stops, STOPS_PER_SEGMENT):
        
        # Origin for the segment: Hub for the first segment (i=0), or the previous segment's destination
        segment_origin = hub_address if i == 0 else ordered_orders[i - 1]['address']
            
        segment_orders = ordered_orders[i : i + STOPS_PER_SEGMENT]
        
        if not segment_orders:
            continue
        
        # Destination is the last stop in the current segment
        segment_destination = segment_orders[-1]['address']
        
        # Waypoints are all stops *except* the destination
        segment_waypoints = [order['address'] for order in segment_orders[:-1]]
        
        waypoints_url_format = '|'.join(segment_waypoints)
        
        # Generate the Google Maps URL
        gmaps_url = (
            f"https://www.google.com/maps/dir/?api=1"
            f"&origin={urllib.parse.quote_plus(segment_origin)}"
            f"&destination={urllib.parse.quote_plus(segment_destination)}"
            f"&waypoints={urllib.parse.quote_plus(waypoints_url_format)}"
            f"&travelmode=driving"
        )
        
        start_stop_index = i + 1
        end_stop_index = i + len(segment_orders)
        
        route_links.append({
            'name': f"Segment {len(route_links) + 1} (Stops {start_stop_index} to {end_stop_index})",
            'url': gmaps_url
        })

    return render_template('page8_map_visual.html',
                           route_coords=full_route_coords,
                           ordered_orders=ordered_orders,
                           total_distance=route_data['total_distance'],
                           route_links=route_links) 


# --- Navigation Deep Link (Kept for compatibility, but segmented links are used) ---
@app.route('/start_navigation_link')
def start_navigation_link():
    if not session.get('logged_in') or session.get('user_type') != 'partner':
        return redirect(url_for('login_select'))
    
    route_data = session.get('route_data')
    if not route_data or not route_data.get('orders_coords'):
        return redirect(url_for('map_visual')) 

    # The Hub is the start point (origin)
    start_lat, start_lon = route_data['start_coord']
    
    # The first order in the optimized sequence is the destination
    first_stop_lat, first_stop_lon = route_data['orders_coords'][0]
    
    # Google Maps URL format for directions 
    map_url = (
        f"https://www.google.com/maps/dir/?api=1"
        f"&origin={start_lat},{start_lon}"
        f"&destination={first_stop_lat},{first_stop_lon}"
        f"&travelmode=driving"
    )
    
    return redirect(map_url)


# --- Main Run Block ---
if __name__ == '__main__':
    os.environ['KMP_DUPLICATE_LIB_OK']='True'
    app.run(debug=True)