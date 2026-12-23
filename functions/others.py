import sys
import os, platform
import getpass

def quit_all():
    os._exit(0)


def os_def(): #Get cli clear cmd for specific system
    platform_system = platform.system()
    if platform_system == "Windows":
        return "cls"
    else:
        return "clear"


def clear(cmd): #clear terminal
    os.system(cmd)


def check(): #Ensure the server is ran only on Unix systems
    if platform.system() == "Windows":
        print("Only for Unix")
        sys.exit()


def get_safe_input(text): #Get safe input from user (input w/o output)
    paswd = getpass.getpass(text)
    return paswd


def write_report(Addr, banned_ip):
    if banned_ip:
        lines = ["Logged IP addresses flagged as potential DDOS threat\n", "Integrate with fail2ban\n", "\n"]
        for ip in banned_ip:
            if ip in Addr:
                lines.append(f"{ip} -> {Addr[ip]}x packets\n")
        with open("../report.txt", "w") as f: f.writelines(lines)


def get_env(default_ddos_protection_val):#Only for docker
    #_ at the end just in case 
    try: access_code = os.getenv("server_access_code_")
    except: access_code = None
    try: 
        ddos_protection = os.getenv("server_packet_limit")
        ddos_protection = int(ddos_protection)
        if ddos_protection > 30: ddos_protection = 30 #More than 30 packet limit is not the best practice
    except: ddos_protection = default_ddos_protection_val

    return access_code, ddos_protection

