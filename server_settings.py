default_ddos_protection_val = 10 #Not using docker? Edit this number to customize the packet limit
port = 9001
max_clients_for_ip = 10 #How much nicknames active can one IP have
time_between_reports = 60 #How much seconds does the program wait till it writes report
TTL_value = 5 #5seconds by default to let the packet live
timeout_val = 120 # For how long the long polling reqeusts are held
TTL_nickname = timeout_val*2 #Time after which the nickname is marked as free again, if the original owner didnt make a request in TLL_nickname amount of time