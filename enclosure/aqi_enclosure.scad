// Parametric 3D-Printable Enclosure for ESP32-C3 + Plantower PMS5003/PMSA003 + SHT40
// Design goals:
//   1. Thermal isolation: ESP32 (heat source) at TOP, PMS in MIDDLE, SHT40 at BOTTOM.
//   2. Airflow isolation: PMS inlet/outlet flush with side wall + internal dividing rib.
//   3. Support-free FDM printing in PETG/ASA (0.2 mm layer height, 2.0 mm wall).
//
// Usage in OpenSCAD:
//   - Set `part = "body"` to export main housing STL
//   - Set `part = "lid"`  to export back cover STL (with wall-mount keyhole)
//   - Set `part = "both"` to preview side by side

/* [Export & Sensor Selection] */
part = "both";          // ["both", "body", "lid"]
sensor_model = "PMS5003"; // ["PMS5003", "PMSA003"]
// Reserve extra bottom space for future I2C sensor (SFA30 HCHO / SCD40 CO2)
with_expansion = false;
// Front cutout + standoffs for 1.3" 4-pin I2C SH1106 OLED (PCB 36.2x31.5, window 30x15.2 mm)
with_oled_13 = true;

/* [Print Parameters (mm)] */
wall = 2.0;
tol = 0.3;              // Clearance for sensor slots & lid fit
corner_r = 4.0;
// Screw hole diameter: 2.2 mm for M2.5 self-tapping, or 3.2 mm for M2.5 heat-set brass inserts
screw_hole_d = 3.2;

$fn = 36;

// --- Derived Dimensions ---
pms_w = (sensor_model == "PMS5003") ? 38.0 : 35.0;
pms_h = (sensor_model == "PMS5003") ? 50.0 : 38.0;
pms_d = (sensor_model == "PMS5003") ? 21.0 : 12.0;

// Three vertical chambers (from bottom Y=0 to top Y=inner_h):
//   1. Bottom: SHT40 (+ optional expansion bay)
//   2. Middle: PMS sensor
//   3. Top:    ESP32-C3 SuperMini + USB-C port (+ optional 1.3" OLED on front face)
bot_h = with_expansion ? 42.0 : 22.0;
mid_h = pms_h + 2 * tol + 4.0;
top_h = with_oled_13 ? 38.0 : 28.0;
baffle_t = 1.8;

inner_w = max(pms_w + 14.0, 56.0);
inner_h = bot_h + baffle_t + mid_h + baffle_t + top_h;
inner_d = max(pms_d + 4.0, 22.0);

outer_w = inner_w + 2 * wall;
outer_h = inner_h + 2 * wall;
outer_d = inner_d + wall; // Open at the back (+Z), closed by lid

// Chamber Y origins (inside)
y_bot = wall;
y_mid = y_bot + bot_h + baffle_t;
y_top = y_mid + mid_h + baffle_t;

module rounded_box(w, h, d, r) {
    hull() {
        for (x = [r, w - r])
            for (y = [r, h - r])
                translate([x, y, 0])
                    cylinder(h = d, r = r);
    }
}

module louver_slots(count, slot_w, slot_h, pitch, depth) {
    for (i = [0 : count - 1]) {
        translate([0, i * pitch, 0])
            cube([slot_w, slot_h, depth]);
    }
}

module screw_boss(x, y, h) {
    translate([x, y, wall])
        difference() {
            cylinder(h = h, d = screw_hole_d + 3.6);
            translate([0, 0, h - 7.0])
                cylinder(h = 7.5, d = screw_hole_d);
        }
}

module enclosure_body() {
    boss_inset = wall + 4.0;
    difference() {
        union() {
            // Outer shell (hollowed)
            difference() {
                rounded_box(outer_w, outer_h, outer_d, corner_r);
                translate([wall, wall, wall])
                    rounded_box(inner_w, inner_h, inner_d + 1.0, max(1.0, corner_r - wall));
            }

            // Thermal baffle 1 (between SHT40 bottom bay and PMS middle bay)
            translate([wall, y_bot + bot_h, wall])
                difference() {
                    cube([inner_w, baffle_t, inner_d - 1.5]);
                    // Narrow wire routing channel on left side
                    translate([4, -0.5, inner_d - 8.5])
                        cube([8, baffle_t + 1.0, 8.0]);
                }

            // Thermal baffle 2 (between PMS middle bay and ESP32 top bay)
            translate([wall, y_mid + mid_h, wall])
                difference() {
                    cube([inner_w, baffle_t, inner_d - 1.5]);
                    // Wire channel on left side
                    translate([4, -0.5, inner_d - 8.5])
                        cube([10, baffle_t + 1.0, 8.0]);
                }

            // PMS cradle guide wall (left side of PMS, pushing PMS ports flush against right wall)
            pms_x = outer_w - wall - pms_w - tol;
            translate([pms_x - 1.8, y_mid + 2.0, wall])
                cube([1.8, pms_h, min(inner_d - 2.0, pms_d)]);

            // PMS bottom stop lip
            translate([pms_x, y_mid + 1.0, wall])
                cube([pms_w - 6.0, 1.5, 6.0]);

            // Divider rib on right wall between PMS inlet and outlet to prevent short-circuit airflow
            translate([outer_w - wall - 1.5, y_mid + pms_h * 0.52, wall])
                cube([1.5, 2.0, min(inner_d - 2.0, pms_d)]);

            // SHT40 standoff pair in bottom chamber
            for (dx = [0, 10]) {
                translate([outer_w / 2 - 5 + dx, y_bot + 10, wall])
                    cylinder(h = 4.0, d = 3.6);
            }

            // ESP32-C3 SuperMini retaining rails in top chamber (22.5 x 18 mm board)
            esp_x = outer_w / 2 - 9.5;
            if (!with_oled_13) {
                translate([esp_x - 1.6, y_top + 4.0, wall])
                    cube([1.6, 20.0, 5.0]);
                translate([esp_x + 19.0, y_top + 4.0, wall])
                    cube([1.6, 20.0, 5.0]);
            }

            // 1.3" OLED mounting posts on inside of front face (spacing 27.2 x 26.5 mm, M2 screws)
            if (with_oled_13) {
                oled_cx = outer_w / 2;
                oled_cy = y_top + top_h / 2;
                for (dx = [-13.6, 13.6])
                    for (dy = [-13.25, 13.25])
                        translate([oled_cx + dx, oled_cy + dy, wall])
                            difference() {
                                cylinder(h = 4.5, d = 4.6);
                                translate([0, 0, 1.0])
                                    cylinder(h = 4.0, d = 1.8);
                            }
            }

            // 4 corner screw bosses for lid
            screw_boss(boss_inset, boss_inset, inner_d);
            screw_boss(outer_w - boss_inset, boss_inset, inner_d);
            screw_boss(boss_inset, outer_h - boss_inset, inner_d);
            screw_boss(outer_w - boss_inset, outer_h - boss_inset, inner_d);
        }

        // --- Cutouts ---

        // 1. Bottom chamber air intake louvers (bottom face + left & right lower walls + front lower)
        // Bottom face slots
        for (x = [wall + 10 : 5 : outer_w - wall - 14]) {
            translate([x, -0.5, wall + 4])
                cube([2.4, wall + 1.0, inner_d - 8]);
        }
        // Front lower vents (SHT40 fresh air intake)
        translate([wall + 10, y_bot + 4, -0.5])
            louver_slots(with_expansion ? 6 : 3, inner_w - 20, 2.2, 5.0, wall + 1.0);
        // Left & right lower vents
        translate([-0.5, y_bot + 4, wall + 4])
            louver_slots(with_expansion ? 6 : 3, wall + 1.0, 2.2, 5.0, inner_d - 8);
        translate([outer_w - wall - 0.5, y_bot + 4, wall + 4])
            louver_slots(with_expansion ? 6 : 3, wall + 1.0, 2.2, 5.0, inner_d - 8);

        // 2. PMS5003/PMSA003 side airflow openings on right wall (split into inlet & outlet zones)
        // Lower port window
        translate([outer_w - wall - 0.5, y_mid + 5.0, wall + 3.0])
            cube([wall + 1.0, pms_h * 0.40, pms_d - 5.0]);
        // Upper port window
        translate([outer_w - wall - 0.5, y_mid + pms_h * 0.58, wall + 3.0])
            cube([wall + 1.0, pms_h * 0.36, pms_d - 5.0]);

        // 3. Top chamber heat exhaust vents (top edge + front top if no OLED)
        for (x = [wall + 10 : 5 : outer_w - wall - 14]) {
            translate([x, outer_h - wall - 0.5, wall + 4])
                cube([2.4, wall + 1.0, inner_d - 8]);
        }
        if (with_oled_13) {
            // 1.3" SH1106 OLED active window (30.6 x 15.8 mm)
            translate([outer_w / 2 - 15.3, y_top + top_h / 2 - 7.9, -0.5])
                cube([30.6, 15.8, wall + 1.0]);
        } else {
            translate([wall + 10, y_top + 10, -0.5])
                louver_slots(3, inner_w - 20, 2.2, 5.0, wall + 1.0);
        }

        // 4. USB-C power cutout on left top wall (for 5V USB-C cable)
        translate([-0.5, y_top + 8.0, wall + 3.0])
            cube([wall + 1.0, 12.0, 7.5]);
    }
}

module enclosure_lid() {
    boss_inset = wall + 4.0;
    lid_t = wall;
    difference() {
        union() {
            rounded_box(outer_w, outer_h, lid_t, corner_r);
            // Alignment lip that sits inside the back opening
            translate([wall + tol, wall + tol, lid_t])
                difference() {
                    rounded_box(inner_w - 2 * tol, inner_h - 2 * tol, 1.8, max(1.0, corner_r - wall));
                    translate([1.4, 1.4, -0.5])
                        rounded_box(inner_w - 2 * tol - 2.8, inner_h - 2 * tol - 2.8, 2.8, max(0.5, corner_r - wall - 1.4));
                }
        }
        // 4 countersunk M2.5 screw holes
        for (pt = [
            [boss_inset, boss_inset],
            [outer_w - boss_inset, boss_inset],
            [boss_inset, outer_h - boss_inset],
            [outer_w - boss_inset, outer_h - boss_inset]
        ]) {
            translate([pt[0], pt[1], -0.5])
                cylinder(h = lid_t + 3.0, d = 2.8);
            translate([pt[0], pt[1], -0.1])
                cylinder(h = 1.2, d1 = 5.2, d2 = 2.8);
        }

        // Wall-mount keyhole slot (centered in upper half)
        kh_x = outer_w / 2;
        kh_y = outer_h * 0.72;
        translate([kh_x, kh_y, -0.5])
            cylinder(h = lid_t + 3.0, d = 9.0);
        translate([kh_x, kh_y + 7.0, -0.5])
            cylinder(h = lid_t + 3.0, d = 4.6);
        translate([kh_x - 2.3, kh_y, -0.5])
            cube([4.6, 7.0, lid_t + 3.0]);
    }
}

// --- Render Selection ---
if (part == "body") {
    enclosure_body();
} else if (part == "lid") {
    enclosure_lid();
} else {
    enclosure_body();
    translate([outer_w + 12, 0, 0])
        enclosure_lid();
}
