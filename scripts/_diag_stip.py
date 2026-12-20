import re, urllib.request, http.cookiejar
j=http.cookiejar.CookieJar(); o=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(j))
UA={"User-Agent":"Mozilla/5.0"}
def get(u):
    try:
        with o.open(urllib.request.Request(u,headers=UA),timeout=120) as r: return r.status, r.headers.get("Content-Type"), r.read()
    except Exception as e: return "ERR", str(e), b""
sid="uq4x9yw8er9huj0hk8ln3sb5gvdmwhmi"
s,c,b=get("https://txdot.app.box.com/s/"+sid); h=b.decode("utf-8","ignore")
print("box page",s,len(b))
for pat in [r'"typedID":"(f_\d+)"', r'"itemID":(\d+)', r'file_id=(f_\d+)', r'"id":(\d{9,})', r'"itemSize":(\d+)', r'"name":"([^"]+\.pdf)"']:
    print(pat, sorted(set(re.findall(pat,h)))[:5])
fid=(re.findall(r'"typedID":"(f_\d+)"',h) or ["f_"+x for x in re.findall(r'"itemID":(\d+)',h)] or [None])[0]
for u in ([f"https://txdot.app.box.com/index.php?rm=box_download_shared_file&shared_name={sid}&file_id={fid}"] if fid else [])+[f"https://txdot.app.box.com/shared/static/{sid}.pdf", f"https://txdot.app.box.com/shared/static/{sid}"]:
    s,c,b=get(u); print("dl",u[-60:],s,c,len(b),b[:5])
for u in ["https://www.txdot.gov/projects/planning/stip.html","https://www.txdot.gov/projects/planning/stip/stip-2027-2030.html"]:
    s,c,b=get(u); h=b.decode("utf-8","ignore"); print(u,s)
    for l in sorted(set(re.findall(r'href="([^"]+)"',h))):
        if re.search(r'stip|box\.com|tableau|\.pdf|\.xlsx',l,re.I): print("  ",l)
for name in ["nov-2026-revision-highway-project-listing.pdf","november-2026-revision-highway-project-listing.pdf","nov-26-highway-projects.pdf","nov-2026-highway-projects.pdf"]:
    s,c,b=get("https://www.txdot.gov/content/dam/docs/division/tpp/stip/"+name); print(name,s,c,len(b))
