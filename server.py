from functions import crypto, others
import os, threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import queue, time, random
from server_settings import *
import sys

LOCK = threading.Lock()
message_queue = queue.Queue()

class ThreadedHandler(SimpleHTTPRequestHandler):
    start_time = time.time()
    #Creating needed files outside of current dir to avoid any files leakage
    os.system("mkdir hosting")
    os.chdir("hosting")

    access_code, ddos_protection = others.get_env(default_ddos_protection_val)
    if access_code is None: access_code = others.get_safe_input("Create password for server access: ")

    private_key, public_key = crypto.generate_keys()
    crypto.save_pub_key(public_key, "key", access_code)

    rooms = {}  # room_name: num_of_clients
    room_leaders = {}  # room_name: nickname

    access_granted: set[str] = set() # IP's allowed
    Addresses: dict[str, int] = {} # IP: request count
    banned_ip: set[str] = set()  # Banned IP's
    ip_clients = {} # 127.0.0.1: 1

    id_to_nickname = {} # a3d3....: admin
    nickname_to_id = {} # -//- reversed ^

    client_queues = {}  # ClientID: queue

    communicating_nickname: set[str] = set() # Awaiting nicknames
    nickname_to_room = {} #Which nickanme is in which room
    nickname_to_key = {} # {admin: key} means we have key for admin username
    rooms_waiting = {} #{nickname: room}
    nickname_room_attempts = {} #NICKNAME: ATT
    last_time_online = {} #nickname: TIMESTAMP
    nickname_to_ip = {} # nickname: ip


    def _notify(self, client_id, body):
        q = self._get_queue(client_id)
        q.put(crypto.base64_encode(body))


    def _get_queue(self, client_id):
        if client_id not in self.client_queues:
            self.client_queues[client_id] = queue.Queue()
        return self.client_queues[client_id]


    def _handle_wait(self, client_id):
        with LOCK:
            q = self._get_queue(client_id)
        try:
            data = q.get(timeout=timeout_val)
            self.respond(200, data,True)
        except queue.Empty:
            try:
                self.send_response(200)
                self.send_header('Content-Type', 'text/plain')
                self.end_headers()
                self.wfile.write(b"TIMEOUT")
            except:
                pass


    def respond(self, code, msg, handler):
        self.send_response(code)
        self.send_header('Content-Type', 'text/plain')
        self.end_headers()
        if not handler: #Not called through handler, parse normally
            if msg == "X":
                msg = msg.encode()
            else:
                msg = crypto.base64_encode(msg)
                
        self.wfile.write(msg)


    def log_info(self, client_ip):
        if (time.time() - self.start_time) > time_between_reports:
            ThreadedHandler.start_time = time.time()
            others.write_report(self.Addresses, self.banned_ip)

        if client_ip in self.access_granted: return

        self.Addresses[client_ip] = self.Addresses.get(client_ip, 0) + 1
        if self.Addresses[client_ip] >= self.ddos_protection:
            (self.banned_ip).add(client_ip)


    def generate_id(self, nickname) -> str:
        characters = ['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h', 'i', 'j', 'k', 'l',
                      'm', 'n', 'o', 'p', 'q', 'r', 's', 't', 'u', 'v', 'w', 'x', 'y', 'z']
        numbers = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"]

        while True:
            client_id = ""
            for _ in range(16):
                if random.choice([0,1]) == 0: #Character
                    if random.choice([0,1]) == 0: #Upper
                        client_id += (random.choice(characters)).upper()
                        continue
                    client_id += random.choice(characters)
                    continue
                client_id += random.choice(numbers)

            if client_id not in self.id_to_nickname:
                self.id_to_nickname[client_id] = nickname
                self.nickname_to_id[nickname] = client_id
                break

        return client_id


    def check_time(self, user_time, client_ip):
        now = time.time()
        if user_time > now + TTL_value: # To tolerate a few seconds ahead of time
            self.write_err(client_ip, "Malicious time value")
            return False
        return now - user_time < TTL_value#Max 5s. Time is set as unix timestamp, so timezones aren't a problem.


    def check_nickname(self, nickname) -> bool:
        return nickname not in self.nickname_to_id


    def check_access(self, client_ip, data, nickname) -> bool:
        if data.split(": ")[1] == crypto.hash_text(self.access_code):
            if nickname in self.nickname_to_room: #Nickname is free, but it has logged data
                self.remove_logs(client_ip, nickname) #Restart variables for this nickname
            if client_ip not in self.access_granted: (self.access_granted).add(client_ip)
            (self.nickname_to_room)[nickname] = 0 #Default room 0
            return True
        return False


    def remove_logs(self, client_ip, nickname): #Remove all logs and queues
        room_name = self.nickname_to_room.get(nickname, 0)
        removing = [self.communicating_nickname, self.nickname_to_room, self.nickname_to_key, self.client_queues,
                    self.rooms_waiting, self.nickname_room_attempts, self.nickname_to_ip]
        if self.ip_clients[client_ip] == 1:
            self.access_granted.remove(client_ip)
            self.Addresses.pop(client_ip)
            self.ip_clients.pop(client_ip)
        else:
            self.ip_clients[client_ip] -= 1
        self.last_time_online.pop(self.nickname_to_id.get(nickname), None)

        for var in removing:
            while nickname in var:
                if type(var) is dict:
                    var.pop(nickname)
                else:
                    var.remove(nickname)
        if nickname in self.nickname_to_id:
            self.id_to_nickname.pop(self.nickname_to_id.pop(nickname))

        # New room leader solution
        if room_name != 0: 
            if self.rooms[room_name] > 1:
                self.rooms[room_name] -= 1
                if room_name in self.room_leaders:
                    if self.room_leaders[room_name] == nickname: #Assign new room leader
                        for k, v in (self.nickname_to_room).items():
                            if v == room_name and k != nickname:
                                self.room_leaders[room_name] = k
                                break
            else:
                self.room_leaders.pop(room_name)
                self.rooms.pop(room_name)

    def write_err(self, client_ip, msg):
        sys.stderr.write(f"{client_ip} -> {msg}\n")
        try:
            self.respond(200, "X", False)
        except BrokenPipeError:
            sys.stderr.write(f"{client_ip} -> Broken Pipe Error\n")


    def do_POST(self):
        client_ip, _ = self.client_address
        content_length = int(self.headers.get('Content-Length', 0))
        data = self.rfile.read(content_length)

        with LOCK: self.log_info(client_ip)

        if client_ip in self.banned_ip: return

        try:
            wait, responded = False, False
            data_temp = crypto.decrypt(self.private_key, data)
            data_temp = data_temp.decode()
        except:
            self.write_err(client_ip, "Invalid key used by other side")
            return

        try:
            #Payload
            client_time = float(data_temp.split("\n")[0])
            client_id = data_temp.split("\n")[1]
            client_action = data_temp.split("\n")[2]
            client_blob = data_temp.split("\n")[3]
        except:
            self.write_err(client_ip, "Invalid request body")
            return

        with LOCK: #Avoid race conditions
            #Checks
            if self.check_time(client_time, client_ip): #TTL hasnt expired

                if client_action.split(":")[0] == "auth": #Auth packet, which contains nickname not ID

                    try:
                        client_key = crypto.load_pub_key(crypto.base64_decode(client_blob))
                    except:
                        self.write_err(client_ip, "Invalid request body")
                        return
    
                    if client_ip in self.ip_clients:
                        if self.ip_clients[client_ip] == max_clients_for_ip:
                            self.respond(200, crypto.encrypt(client_key, "TMC"),False) #TMC = Too many clients
                            return
    
                    if client_id in self.nickname_to_id:
                        if time.time() - self.last_time_online[self.nickname_to_id[client_id]] > TTL_nickname: #Nickname owner went offline for a certain amount of time? Rewrite data
                            self.remove_logs(self.nickname_to_ip[client_id], client_id) # Remove logs of the last client
                        else:
                            self.respond(200, crypto.encrypt(client_key, "TAKEN"),False)
                            return

                    if not self.check_access(client_ip, client_action, client_id): #Access_code is wrong, which should be redundant atp
                        return

                    if not responded: # Server did not yet respond
                        # Updating variables
                        (self.nickname_to_key)[client_id] = client_key
                        (self.nickname_to_ip)[client_id] = client_ip
                        (self.nickname_room_attempts)[client_id] = 0
                        client_id = self.generate_id(client_id)
                        (self.ip_clients)[client_ip] = self.ip_clients.get(client_ip, 0) + 1
                        (self.last_time_online)[client_id] = client_time

                        self.respond(200, crypto.encrypt(client_key, f"{client_id}"),False)

                elif client_ip in self.access_granted:
                    try:
                        nickname = self.id_to_nickname[client_id]
                        if not client_ip == self.nickname_to_ip[nickname]:
                            self.write_err(client_ip, "Malicious request regarding session hijacking!")
                            return
                        (self.last_time_online)[client_id] = client_time #Log last time online
                    except:
                        self.write_err(client_ip, "Invalid client_id entered")
                        return

                    client_key = self.nickname_to_key[nickname]
                    if self.nickname_room_attempts[nickname] > 3: #3 wrong room passwords guesses? Ignore nickname to avoid bruteforcing
                        self.respond(200, crypto.encrypt(client_key, "BANNED"),False)
                        return

                    if client_action == "room_info":
                        lines = []
                        for k, v in (self.rooms).items():
                            lines.append(f"{k}: {v} online")
                        self.respond(200, crypto.encrypt(client_key, '\n'.join(lines)),False)

                    elif client_action.split(":")[0] == "room_join":
                        try:
                            selected_room = client_action.split(": ")[1]
                        except:
                            self.write_err(client_ip, "Invalid client_room entered")
                            return

                        if selected_room in self.rooms:
                            (self.rooms_waiting)[nickname] = selected_room
                            wait = True
                            other_side = self.room_leaders[selected_room]
                            other_side_key = self.nickname_to_key[other_side]
                            self._notify(other_side, crypto.encrypt(other_side_key, "\n".join(["REQ", nickname, client_blob])))
                        else:
                            self.respond(200, crypto.encrypt(client_key, "Unavailable"),False)

                    elif client_action.split(":")[0] == "room_create":
                        selected_room = client_action.split(": ")[1]
                        if selected_room in self.rooms:
                            self.respond(200, crypto.encrypt(client_key, "Taken"),False)
                        else:
                            (self.rooms).update({selected_room: 1})
                            (self.room_leaders).update({selected_room: nickname})
                            (self.communicating_nickname).add(nickname)
                            (self.nickname_to_room).update({nickname: selected_room})
                            self.respond(200, crypto.encrypt(client_key, "Success"),False)

                    elif client_action.split(":")[0] == "room_respond":
                        selected_room = self.nickname_to_room[nickname]
                        if nickname == self.room_leaders[selected_room]: #Does responder have the privileges?
                            try:
                                # Either: Wrong,Nickname or just Nickname
                                other_side_nickname = client_action.split(": ", 1)[1]
                                oth = other_side_nickname.split(",", 1)
                                if oth[0] == "WRONG":
                                    other_side_nickname = oth[1]
                                    self.nickname_room_attempts[other_side_nickname] += 1
                                    other_side_key = self.nickname_to_key[other_side_nickname]
                                    self._notify(other_side_nickname, crypto.encrypt(other_side_key, "Wrong"))

                                elif other_side_nickname in self.rooms_waiting: #Is the other side really waiting for key?
                                    if self.rooms_waiting[other_side_nickname] == self.nickname_to_room[nickname]: #Is the other side waiting for this room key?
                                        self.rooms[selected_room] += 1
                                        other_side_key = self.nickname_to_key[other_side_nickname]
                                        self.nickname_to_room[other_side_nickname] = selected_room
                                        (self.communicating_nickname).add(other_side_nickname)
                                        (self.rooms_waiting).pop(other_side_nickname)
                                        self.nickname_room_attempts[other_side_nickname] = 0 #Reset ATT
                                        # Client blob should be the room pub key
                                        self._notify(other_side_nickname, crypto.encrypt(other_side_key, client_blob))
                                        # Notify clients about new occupant
                                        room = self.nickname_to_room[nickname]
                                        for k, v in (self.nickname_to_room).items():
                                            if v == room and k not in {nickname, other_side_nickname}:
                                                self._notify(k, crypto.encrypt(self.nickname_to_key[k], f"new_client: {other_side_nickname}"))
        
                                self.respond(200, crypto.encrypt(client_key, "OK"),False)

                            except:
                                self.write_err(client_ip, "Invalid room_respond request")
                                return
                        else:
                            self.write_err(client_ip, "Malicious request in room_respond privilege check")
                            return
                       
                    elif client_action == "room_details":
                        self.respond(200, crypto.encrypt(client_key, f"{self.rooms[self.nickname_to_room[nickname]]}"),False)

                    elif client_action == "load_msg" and nickname in self.communicating_nickname:
                        wait = True

                    elif client_action == "send_msg" and nickname in self.communicating_nickname:
                        room = self.nickname_to_room[nickname]
                        for k, v in (self.nickname_to_room).items():
                            if v == room and k != nickname:
                                other_side_key = self.nickname_to_key[k]
                                msg = "\n".join([f"{nickname}", client_blob])
                                self._notify(k, crypto.encrypt(other_side_key, msg))
                        self.respond(200, crypto.encrypt(client_key, "OK"),False)

                    elif client_action == "QUIT":
                        self.remove_logs(client_ip, nickname)
                        self.respond(200, crypto.encrypt(client_key, "OK"),False)

                    else:
                        self.respond(200, crypto.encrypt(client_key, "X"),False)

        if wait == True: #Long poll outside of LOCK
            self._handle_wait(nickname)
                 
    def do_GET(self):
        client_ip, _ = self.client_address
        with LOCK: 
            self.log_info(client_ip)
        if client_ip not in self.banned_ip:
            super().do_GET()

def main():
    others.check() #Check supported OS
    #Ensure clear terminal
    time.sleep(1)
    clear_cmd = others.os_def()
    others.clear(clear_cmd)
    #Start server
    server = ThreadingHTTPServer(('', port), ThreadedHandler)
    print("server is running...")
    server.serve_forever()                

if __name__ == "__main__":
    main()