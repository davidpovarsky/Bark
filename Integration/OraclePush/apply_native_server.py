#!/usr/bin/env python3
"""Apply iTorah APNs configuration to the pinned native Bark server.
Never use or print upstream provider credentials. Staging is explicitly disabled for pushes.
"""
import pathlib, re, subprocess, sys
ROOT=pathlib.Path(sys.argv[1]).resolve()
PIN="a365aa9ddc9362495efffb3db4358b7c12beb963"
assert subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True).strip()==PIN
assert not subprocess.check_output(["git","-C",str(ROOT),"status","--porcelain"],text=True).strip()
path=ROOT/"apns/apns.go"
s=path.read_text()
def replace(old,new):
 global s
 assert s.count(old)==1, "unexpected upstream source"
 s=s.replace(old,new)
replace('"net/http"','"net/http"\n\t"os"')
replace('topic          = "me.fin.bark"\n\twatchOSTopic   = "me.fin.bark.watch"\n\tkeyID          = "LH4T9V5U4R"\n\tteamID         = "5U8LBRXG3A"\n\t','')
replace('var clients = make(chan *apns2.Client, 1)', '''var clients = make(chan *apns2.Client, 1)
var staging = os.Getenv("ITORAH_APNS_STAGING") == "1"
var topic = os.Getenv("APNS_TOPIC")
var watchOSTopic = os.Getenv("APNS_WATCH_TOPIC")
var keyID = os.Getenv("APNS_KEY_ID")
var teamID = os.Getenv("APNS_TEAM_ID")''')
replace('ReCreateAPNS(1)\n}', '''if err := ReCreateAPNS(1); err != nil {
        logger.Fatalf("APNs configuration: %v", err)
    }
}''')
replace('if maxClientCount < 1 {', '''if staging {
        logger.Info("iTorah staging: delivery disabled; no APNs credentials loaded")
        return nil
    }
    if maxClientCount < 1 {''')
replace('authKey, err := token.AuthKeyFromBytes([]byte(apnsPrivateKey))','''if topic == "" || !strings.HasPrefix(topic, "com.itorah.") || keyID == "" || teamID == "" {
        return fmt.Errorf("missing iTorah APNs topic, key ID or team ID")
    }
    if env := os.Getenv("APNS_ENVIRONMENT"); env != "" && env != "production" && env != "sandbox" {
        return fmt.Errorf("invalid APNs environment")
    }
    keyFile := os.Getenv("APNS_PRIVATE_KEY_FILE")
    if keyFile == "" {
        return fmt.Errorf("APNS_PRIVATE_KEY_FILE is required")
    }
    keyBytes, err := os.ReadFile(keyFile)
    if err != nil {
        return fmt.Errorf("cannot read configured APNs key file")
    }
    authKey, err := token.AuthKeyFromBytes(keyBytes)''')
replace('Host: apns2.HostProduction,','''Host: apns2.HostProduction,''')
replace('clients <- client\n\t}', '''if os.Getenv("APNS_ENVIRONMENT") == "sandbox" {
            client.Host = apns2.HostDevelopment
        }
        clients <- client
    }''')
replace('func Push(msg *PushMessage) (code int, err error) {','''func Push(msg *PushMessage) (code int, err error) {
    if staging {
        return 503, fmt.Errorf("APNs delivery intentionally disabled in staging")
    }
    if msg.DeviceType == "watchos" && watchOSTopic == "" {
        return 400, fmt.Errorf("watchOS topic not configured")
    }''')
path.write_text(s)
cert=ROOT/"apns/apns_certs.go"
old=cert.read_text()
new,n=re.subn(r'(?:var|const)\s+apnsPrivateKey\s*=\s*`[\s\S]*?`\s*', '', old, count=1)
assert n==1 and "apnsPrivateKey" not in new
cert.write_text(new)
print("iTorah APNs overlay applied; embedded vendor provider key removed")


# Registration tokens, notification contents and device keys must never appear
# in request logs or generated URL traces. Keep only method/status/latency.
router=ROOT/"router.go"
body=router.read_text()
old='${time}     INFO    ${ip} -> [${status}] ${method} ${latency} ${route} => ${url} ${body}\\n'
new='${time}     INFO    [${status}] ${method} ${latency}\\n'
assert body.count(old)==1, "unexpected upstream logging configuration"
router.write_text(body.replace(old,new))
print("Native HTTP request log redacted")


# The authenticated loopback gateway generates a 256-bit device capability.
# Native bbolt must preserve this explicit key on its first registration.
# The native HTTP listener is not publicly exposed.
bbolt=ROOT/"database/bbolt.go"
s=bbolt.read_text()
old='if key == "" || bucket.Get([]byte(key)) == nil {'
assert s.count(old)==1, "unexpected native device key allocation"
s=s.replace(old, 'if key == "" {')
s=s.replace('// If the deviceKey is empty or the corresponding deviceToken cannot be obtained from the database,\n\t\t// it is considered as a new device registration', '// Preserve an explicit authenticated gateway-provided key, including on first registration.')
bbolt.write_text(s)
print("Native bbolt preserves explicit gateway keys")
