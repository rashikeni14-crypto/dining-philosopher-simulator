#include <iostream>
#include <vector>
#include <queue>
#include <stack>
#include <string>
#include <algorithm>
#include <limits>
#include <iomanip>
#include <functional>

using namespace std;

const double INF = numeric_limits<double>::max();

struct Junction {
    int id;
    string name;
    string type;
};

struct Road {
    int to;
    double distanceKm;
    double travelTimeMin;
    int trafficLevel;       // 1 = Low, 2 = Medium, 3 = High
    bool blocked;
};

struct Hospital {
    int id;
    string name;
    int junctionId;
    int availableBeds;
};

struct Ambulance {
    int id;
    int stationJunction;
    int currentJunction;
    bool available;
};

struct Emergency {
    int id;
    int location;
    int severity;           // 1 (low) to 10 (critical)
    string description;
    int arrivalOrder;
};

// Higher severity is served first. For equal severity, older request first.
struct EmergencyComparator {
    bool operator()(const Emergency& a, const Emergency& b) const {
        if (a.severity != b.severity)
            return a.severity < b.severity;
        return a.arrivalOrder > b.arrivalOrder;
    }
};

struct PathResult {
    vector<double> distance;
    vector<int> parent;
};

class SmartCity {
private:
    vector<Junction> junctions;
    vector<vector<Road> > graph;
    vector<Hospital> hospitals;
    vector<Ambulance> ambulances;
    priority_queue<Emergency, vector<Emergency>, EmergencyComparator> emergencyQueue;
    int nextEmergencyId;
    int arrivalCounter;

    bool validJunction(int id) const {
        return id >= 0 && id < static_cast<int>(junctions.size());
    }

    void addRoadInternal(int u, int v, double distance,
                         double time, int trafficLevel) {
        graph[u].push_back({v, distance, time, trafficLevel, false});
        graph[v].push_back({u, distance, time, trafficLevel, false});
    }

    int findRoadIndex(int u, int v) const {
        if (!validJunction(u) || !validJunction(v)) return -1;
        for (int i = 0; i < static_cast<int>(graph[u].size()); ++i) {
            if (graph[u][i].to == v) return i;
        }
        return -1;
    }

    PathResult dijkstra(int source) const {
        PathResult result;
        int n = static_cast<int>(junctions.size());
        result.distance.assign(n, INF);
        result.parent.assign(n, -1);

        typedef pair<double, int> State; // (time, junction)
        priority_queue<State, vector<State>, greater<State> > pq;

        result.distance[source] = 0.0;
        pq.push(make_pair(0.0, source));

        while (!pq.empty()) {
            State current = pq.top();
            pq.pop();

            double currentTime = current.first;
            int u = current.second;

            if (currentTime > result.distance[u]) continue;

            for (size_t i = 0; i < graph[u].size(); ++i) {
                const Road& road = graph[u][i];
                if (road.blocked) continue;

                int v = road.to;
                double candidate = currentTime + road.travelTimeMin;

                if (candidate < result.distance[v]) {
                    result.distance[v] = candidate;
                    result.parent[v] = u;
                    pq.push(make_pair(candidate, v));
                }
            }
        }
        return result;
    }

    vector<int> reconstructPath(int source, int destination,
                                const vector<int>& parent) const {
        vector<int> path;
        if (source == destination) {
            path.push_back(source);
            return path;
        }

        int current = destination;
        while (current != -1) {
            path.push_back(current);
            if (current == source) break;
            current = parent[current];
        }

        if (path.empty() || path.back() != source)
            return vector<int>();

        reverse(path.begin(), path.end());
        return path;
    }

    void printPath(const vector<int>& path) const {
        if (path.empty()) {
            cout << "No available route.\n";
            return;
        }

        for (size_t i = 0; i < path.size(); ++i) {
            cout << junctions[path[i]].name;
            if (i + 1 < path.size()) cout << " -> ";
        }
        cout << "\n";
    }

    void loadSampleCity() {
        junctions = {
            {0, "City Centre", "Commercial"},
            {1, "Railway Station", "Transport"},
            {2, "University", "Educational"},
            {3, "Central Hospital", "Hospital"},
            {4, "Airport", "Transport"},
            {5, "Industrial Area", "Industrial"},
            {6, "North Hospital", "Hospital"},
            {7, "Bus Terminal", "Transport"},
            {8, "Shopping Mall", "Commercial"},
            {9, "Residential Area", "Residential"},
            {10, "South Hospital", "Hospital"},
            {11, "Stadium", "Public"},
            {12, "Technology Park", "Industrial"},
            {13, "Police Station", "Emergency"},
            {14, "Fire Station", "Emergency"}
        };

        graph.assign(junctions.size(), vector<Road>());

        // (from, to, distance in km, estimated travel time in minutes, traffic level)
        addRoadInternal(0, 1, 2.0, 5.0, 2);
        addRoadInternal(0, 2, 3.0, 7.0, 2);
        addRoadInternal(0, 3, 4.0, 8.0, 2);
        addRoadInternal(0, 7, 2.5, 6.0, 1);
        addRoadInternal(0, 8, 1.5, 4.0, 3);
        addRoadInternal(1, 2, 2.0, 4.0, 1);
        addRoadInternal(1, 4, 8.0, 12.0, 2);
        addRoadInternal(1, 7, 3.0, 6.0, 2);
        addRoadInternal(2, 3, 2.0, 4.0, 1);
        addRoadInternal(2, 9, 5.0, 10.0, 2);
        addRoadInternal(3, 6, 6.0, 10.0, 2);
        addRoadInternal(3, 10, 7.0, 12.0, 2);
        addRoadInternal(4, 5, 5.0, 9.0, 2);
        addRoadInternal(4, 12, 6.0, 10.0, 1);
        addRoadInternal(5, 12, 3.0, 6.0, 2);
        addRoadInternal(5, 14, 4.0, 8.0, 2);
        addRoadInternal(6, 9, 3.0, 6.0, 1);
        addRoadInternal(6, 13, 4.0, 7.0, 1);
        addRoadInternal(7, 8, 2.0, 4.0, 2);
        addRoadInternal(7, 11, 4.0, 8.0, 2);
        addRoadInternal(8, 9, 2.0, 5.0, 3);
        addRoadInternal(8, 11, 3.0, 6.0, 2);
        addRoadInternal(9, 10, 4.0, 7.0, 1);
        addRoadInternal(10, 11, 3.0, 6.0, 1);
        addRoadInternal(11, 14, 5.0, 9.0, 2);
        addRoadInternal(12, 13, 3.0, 5.0, 1);
        addRoadInternal(13, 14, 2.0, 4.0, 1);
        addRoadInternal(2, 12, 7.0, 11.0, 2);

        hospitals = {
            {1, "Central Hospital", 3, 20},
            {2, "North Hospital", 6, 15},
            {3, "South Hospital", 10, 12}
        };

        ambulances = {
            {101, 0, 0, true},
            {102, 0, 0, true},
            {103, 7, 7, true},
            {104, 7, 7, true},
            {105, 13, 13, true},
            {106, 13, 13, true}
        };
    }

public:
    SmartCity() : nextEmergencyId(1), arrivalCounter(0) {
        loadSampleCity();
    }

    void displayJunctions() const {
        cout << "\n========== SMARTVILLE JUNCTIONS ==========\n";
        cout << left << setw(5) << "ID" << setw(25) << "Junction"
             << "Type\n";
        for (size_t i = 0; i < junctions.size(); ++i) {
            cout << left << setw(5) << junctions[i].id
                 << setw(25) << junctions[i].name
                 << junctions[i].type << "\n";
        }
    }

    void displayRoadNetwork() const {
        cout << "\n========== ROAD NETWORK (ADJACENCY LIST) ==========\n";
        for (size_t u = 0; u < graph.size(); ++u) {
            cout << junctions[u].id << " - " << junctions[u].name << ":\n";
            for (size_t i = 0; i < graph[u].size(); ++i) {
                const Road& r = graph[u][i];
                cout << "   -> " << junctions[r.to].name
                     << " | " << r.distanceKm << " km"
                     << " | " << r.travelTimeMin << " min"
                     << " | Traffic: " << r.trafficLevel
                     << " | " << (r.blocked ? "BLOCKED" : "OPEN")
                     << "\n";
            }
        }
    }

    void addRoad() {
        int u, v, traffic;
        double distance, time;

        displayJunctions();
        cout << "\nEnter source junction ID: ";
        cin >> u;
        cout << "Enter destination junction ID: ";
        cin >> v;

        if (!validJunction(u) || !validJunction(v) || u == v) {
            cout << "Invalid junction IDs. A road must connect two different valid junctions.\n";
            return;
        }
        if (findRoadIndex(u, v) != -1) {
            cout << "A road between these junctions already exists.\n";
            return;
        }

        cout << "Enter distance (km): ";
        cin >> distance;
        cout << "Enter estimated travel time (minutes): ";
        cin >> time;
        cout << "Enter traffic level (1=Low, 2=Medium, 3=High): ";
        cin >> traffic;

        if (distance <= 0 || time <= 0 || traffic < 1 || traffic > 3) {
            cout << "Invalid road values. Distance and time must be positive; traffic must be 1-3.\n";
            return;
        }

        addRoadInternal(u, v, distance, time, traffic);
        cout << "Road added successfully in both directions.\n";
    }

    void changeRoadStatus(bool block) {
        int u, v;
        displayJunctions();
        cout << "\nEnter first junction ID: ";
        cin >> u;
        cout << "Enter second junction ID: ";
        cin >> v;

        int index = findRoadIndex(u, v);
        if (index == -1) {
            cout << "Road not found. Check the junction IDs and connection.\n";
            return;
        }

        int reverseIndex = findRoadIndex(v, u);
        graph[u][index].blocked = block;
        if (reverseIndex != -1)
            graph[v][reverseIndex].blocked = block;

        cout << "Road " << (block ? "blocked" : "reopened")
             << " successfully.\n";
        cout << "New route calculations will use the updated road network.\n";
    }

    void bfsTraversal() const {
        int source;
        displayJunctions();
        cout << "\nEnter starting junction ID for BFS: ";
        cin >> source;

        if (!validJunction(source)) {
            cout << "Invalid junction ID.\n";
            return;
        }

        vector<bool> visited(junctions.size(), false);
        queue<int> q;
        visited[source] = true;
        q.push(source);

        cout << "\nBFS traversal:\n";
        while (!q.empty()) {
            int u = q.front();
            q.pop();
            cout << junctions[u].name << "\n";

            for (size_t i = 0; i < graph[u].size(); ++i) {
                const Road& r = graph[u][i];
                if (!r.blocked && !visited[r.to]) {
                    visited[r.to] = true;
                    q.push(r.to);
                }
            }
        }
        cout << "BFS completed. Blocked roads were ignored.\n";
    }

    void dfsTraversal() const {
        int source;
        displayJunctions();
        cout << "\nEnter starting junction ID for DFS: ";
        cin >> source;

        if (!validJunction(source)) {
            cout << "Invalid junction ID.\n";
            return;
        }

        vector<bool> visited(junctions.size(), false);
        stack<int> st;
        st.push(source);

        cout << "\nDFS traversal:\n";
        while (!st.empty()) {
            int u = st.top();
            st.pop();

            if (visited[u]) continue;
            visited[u] = true;
            cout << junctions[u].name << "\n";

            // Reverse iteration makes the displayed order more predictable.
            for (int i = static_cast<int>(graph[u].size()) - 1; i >= 0; --i) {
                const Road& r = graph[u][i];
                if (!r.blocked && !visited[r.to])
                    st.push(r.to);
            }
        }
        cout << "DFS completed. Blocked roads were ignored.\n";
    }

    void findShortestRoute() const {
        int source, destination;
        displayJunctions();
        cout << "\nEnter starting junction ID: ";
        cin >> source;
        cout << "Enter destination junction ID: ";
        cin >> destination;

        if (!validJunction(source) || !validJunction(destination)) {
            cout << "Invalid junction ID.\n";
            return;
        }

        PathResult result = dijkstra(source);
        if (result.distance[destination] == INF) {
            cout << "No available route between these junctions.\n";
            return;
        }

        vector<int> path = reconstructPath(source, destination, result.parent);
        cout << "\nFastest route:\n";
        printPath(path);
        cout << fixed << setprecision(2)
             << "Estimated travel time: "
             << result.distance[destination] << " minutes\n";
    }

    void registerEmergency() {
        Emergency e;
        displayJunctions();

        e.id = nextEmergencyId++;
        cout << "\nEnter emergency location junction ID: ";
        cin >> e.location;

        if (!validJunction(e.location)) {
            cout << "Invalid junction ID. Emergency was not registered.\n";
            --nextEmergencyId;
            return;
        }

        cout << "Enter severity (1=Low, 10=Critical): ";
        cin >> e.severity;
        if (e.severity < 1 || e.severity > 10) {
            cout << "Severity must be between 1 and 10.\n";
            --nextEmergencyId;
            return;
        }

        cout << "Enter short emergency description (one word): ";
        cin >> e.description;

        e.arrivalOrder = arrivalCounter++;
        emergencyQueue.push(e);

        cout << "Emergency #" << e.id
             << " registered and added to the priority queue.\n";
    }

    void displayEmergencyQueue() {
        if (emergencyQueue.empty()) {
            cout << "\nNo pending emergency requests.\n";
            return;
        }

        // Copy the queue so displaying it does not remove requests.
        priority_queue<Emergency, vector<Emergency>, EmergencyComparator> temp =
            emergencyQueue;

        cout << "\n========== PENDING EMERGENCIES ==========\n";
        while (!temp.empty()) {
            Emergency e = temp.top();
            temp.pop();
            cout << "Emergency #" << e.id
                 << " | Location: " << junctions[e.location].name
                 << " | Severity: " << e.severity
                 << " | Description: " << e.description << "\n";
        }
    }

    void displayAmbulancesAndHospitals() const {
        cout << "\n========== AMBULANCE STATUS ==========\n";
        for (size_t i = 0; i < ambulances.size(); ++i) {
            const Ambulance& a = ambulances[i];
            cout << "Ambulance " << a.id
                 << " | Current location: " << junctions[a.currentJunction].name
                 << " | " << (a.available ? "AVAILABLE" : "BUSY") << "\n";
        }

        cout << "\n========== HOSPITAL STATUS ==========\n";
        for (size_t i = 0; i < hospitals.size(); ++i) {
            const Hospital& h = hospitals[i];
            cout << h.name << " | Location: "
                 << junctions[h.junctionId].name
                 << " | Available beds: " << h.availableBeds << "\n";
        }
    }

    void dispatchNextEmergency() {
        if (emergencyQueue.empty()) {
            cout << "\nThere are no pending emergencies to dispatch.\n";
            return;
        }

        Emergency e = emergencyQueue.top();

        int bestAmbulanceIndex = -1;
        double bestAmbulanceTime = INF;
        PathResult bestAmbulancePath;

        // The graph is undirected, so one Dijkstra run from the emergency
        // location gives distances to every available ambulance.
        PathResult fromEmergency = dijkstra(e.location);

        for (size_t i = 0; i < ambulances.size(); ++i) {
            if (!ambulances[i].available) continue;

            int location = ambulances[i].currentJunction;
            if (fromEmergency.distance[location] < bestAmbulanceTime) {
                bestAmbulanceTime = fromEmergency.distance[location];
                bestAmbulanceIndex = static_cast<int>(i);
            }
        }

        if (bestAmbulanceIndex == -1 || bestAmbulanceTime == INF) {
            cout << "\nCannot dispatch emergency #" << e.id
                 << ": no reachable available ambulance.\n";
            cout << "The request remains in the priority queue.\n";
            return;
        }

        // Find the nearest hospital with available beds from the emergency.
        int bestHospitalIndex = -1;
        double bestHospitalTime = INF;

        for (size_t i = 0; i < hospitals.size(); ++i) {
            if (hospitals[i].availableBeds <= 0) continue;

            int hospitalLocation = hospitals[i].junctionId;
            if (fromEmergency.distance[hospitalLocation] < bestHospitalTime) {
                bestHospitalTime = fromEmergency.distance[hospitalLocation];
                bestHospitalIndex = static_cast<int>(i);
            }
        }

        if (bestHospitalIndex == -1 || bestHospitalTime == INF) {
            cout << "\nCannot dispatch emergency #" << e.id
                 << ": no reachable hospital with available beds.\n";
            cout << "The request remains in the priority queue.\n";
            return;
        }

        // We have a feasible ambulance and hospital. Now remove the request.
        emergencyQueue.pop();

        Ambulance& ambulance = ambulances[bestAmbulanceIndex];
        Hospital& hospital = hospitals[bestHospitalIndex];

        PathResult fromAmbulance = dijkstra(ambulance.currentJunction);
        vector<int> ambulanceRoute =
            reconstructPath(ambulance.currentJunction, e.location,
                            fromAmbulance.parent);
        vector<int> hospitalRoute =
            reconstructPath(e.location, hospital.junctionId,
                            fromEmergency.parent);

        cout << "\n========== EMERGENCY DISPATCH REPORT ==========\n";
        cout << "Emergency ID: " << e.id << "\n";
        cout << "Description: " << e.description << "\n";
        cout << "Severity: " << e.severity << "/10\n";

        cout << "\nAssigned ambulance: " << ambulance.id << "\n";
        cout << "Ambulance route to emergency:\n";
        printPath(ambulanceRoute);
        cout << "Ambulance estimated arrival time: "
             << fixed << setprecision(2)
             << bestAmbulanceTime << " minutes\n";

        cout << "\nSelected hospital: " << hospital.name << "\n";
        cout << "Emergency location to hospital route:\n";
        printPath(hospitalRoute);
        cout << "Estimated hospital travel time: "
             << bestHospitalTime << " minutes\n";

        // Simulation assumption: ambulance completes this assignment,
        // transports the patient and becomes available at the hospital.
        ambulance.currentJunction = hospital.junctionId;
        ambulance.available = false;
        hospital.availableBeds--;

        cout << "\nDispatch successful. Ambulance is now marked BUSY.\n";
        cout << "One hospital bed has been reserved in this simulation.\n";
        cout << "Use the ambulance return option after simulating completion.\n";
    }

    void completeAmbulanceTrip() {
        int ambulanceId;
        cout << "\nEnter ambulance ID to mark as available: ";
        cin >> ambulanceId;

        for (size_t i = 0; i < ambulances.size(); ++i) {
            if (ambulances[i].id == ambulanceId) {
                if (ambulances[i].available) {
                    cout << "This ambulance is already available.\n";
                    return;
                }
                ambulances[i].available = true;
                cout << "Ambulance " << ambulanceId
                     << " is now marked AVAILABLE at "
                     << junctions[ambulances[i].currentJunction].name << ".\n";
                return;
            }
        }
        cout << "Ambulance ID not found.\n";
    }

    void displayMenu() const {
        cout << "\n\n";
        cout << "====================================================\n";
        cout << "     SMART CITY TRAFFIC & EMERGENCY SYSTEM\n";
        cout << "                    SMARTVILLE\n";
        cout << "====================================================\n";
        cout << "1.  Display all junctions\n";
        cout << "2.  Display road network\n";
        cout << "3.  Add a new road\n";
        cout << "4.  Block a road\n";
        cout << "5.  Reopen a road\n";
        cout << "6.  BFS traversal\n";
        cout << "7.  DFS traversal\n";
        cout << "8.  Find fastest route (Dijkstra)\n";
        cout << "9.  Register emergency request\n";
        cout << "10. Display pending emergency requests\n";
        cout << "11. Dispatch highest-priority emergency\n";
        cout << "12. Display ambulance and hospital status\n";
        cout << "13. Mark ambulance available (trip completed)\n";
        cout << "0.  Exit\n";
        cout << "====================================================\n";
        cout << "Enter your choice: ";
    }

    void run() {
        int choice;
        do {
            displayMenu();
            if (!(cin >> choice)) {
                cout << "\nInvalid input. Please restart and enter numeric menu choices.\n";
                return;
            }

            switch (choice) {
                case 1: displayJunctions(); break;
                case 2: displayRoadNetwork(); break;
                case 3: addRoad(); break;
                case 4: changeRoadStatus(true); break;
                case 5: changeRoadStatus(false); break;
                case 6: bfsTraversal(); break;
                case 7: dfsTraversal(); break;
                case 8: findShortestRoute(); break;
                case 9: registerEmergency(); break;
                case 10: displayEmergencyQueue(); break;
                case 11: dispatchNextEmergency(); break;
                case 12: displayAmbulancesAndHospitals(); break;
                case 13: completeAmbulanceTrip(); break;
                case 0:
                    cout << "\nThank you for using SmartVille Traffic Management System.\n";
                    break;
                default:
                    cout << "\nInvalid choice. Please select a menu option from 0 to 13.\n";
            }
        } while (choice != 0);
    }
};

int main() {
    cout << "SMART CITY PROJECT STARTED!" << endl;

    SmartCity city;

    cout << "CITY OBJECT CREATED!" << endl;

    city.run();

    cout << "PROGRAM ENDED!" << endl;

    return 0;
}
