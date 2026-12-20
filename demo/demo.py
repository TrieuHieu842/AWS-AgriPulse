"""AgriPulse: dữ liệu minh họa cục bộ, dùng bộ quy tắc TV2 và bộ soạn thư TV4."""
import json, os, subprocess, sys, tkinter as tk
from tkinter import messagebox
from pathlib import Path
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

base = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(base/"analytics"), str(base/"notification/src")]
from src.engines.price_analytics import analyze_prices
from src.engines.reliability import apply_reliability_gate
from worker import VN, EMAIL, Worker, parse, format_mail, recipient_matches

labels = {"DIGEST":"1   Bản tin theo vùng", "PRICE_CHANGE":"2   Cảnh báo ngưỡng giá",
          "CORRECTION":"3   Đính chính bản tin"}
notes = {"DIGEST":"Bản tin sáng  •  Buôn Ma Thuột có khung khô ráo từ 09:00 đến 12:00.",
         "PRICE_CHANGE":"Giá tăng từ 79.000 lên 81.000 đ/kg, vượt ngưỡng 80.000 đ/kg.",
         "CORRECTION":"Dự báo thay đổi  •  Khung khô ráo đã mất, cần đính chính bản tin sáng."}

class Sample:
    def __init__(self, now, kind):
        self.time = now.isoformat()
        day = now.astimezone(VN).date()
        self.day = day.isoformat()
        self.prices = [((day-timedelta(days=1)).isoformat(),79000),(self.day,81000)]
        self.quote = analyze_prices([dict(marketDate=d,priceVndPerKg=p) for d,p in self.prices],
                                    market_region_id="dak-lak")
        fix = kind=="CORRECTION"
        advice = dict(ruleId="RULE_DRY_WINDOW_CARE",reviewStatus="APPROVED",
                      message="Dự báo khô ráo từ 09:00 đến 12:00. Kiểm tra thời tiết trước khi phơi.")
        prior = dict(status="FRESH",advice=[advice],weatherWindows={"windows":[{"start":"09:00","end":"12:00"}]})
        result = apply_reliability_gate(current_record=self.latest_weather("", "CURRENT"),
            forecast_record=self.latest_weather("", "FORECAST"),current_health=self.health("",""),
            forecast_health=self.health("",""),secondary_current=None,raw_advice=[] if fix else [advice],
            weather_windows={"windows":[]} if fix else prior["weatherWindows"],previous_insight=prior if fix else None,now=now)
        self.deadline = now + timedelta(minutes=45)
        self.brief = dict(regionName="Buôn Ma Thuột",weatherRegionId="dl-bmt",marketRegionId="dak-lak",
            version=2 if fix else 1,isFixture=True,expiresAt=self.deadline.isoformat(),status=result["status"],
            weather={"current":{"temperatureC":25}},advice=result["advice"])
        self.digest = "dl-bmt:DIGEST:"+self.day
        payload = dict(vnDate=self.day,status=result["status"])
        if fix:
            if not result["correctionNeeded"] or result["correctionReason"]!="WINDOW_REVOKED":
                raise RuntimeError("TV2 chưa xác định được lý do đính chính.")
            payload.update(reason=result["correctionReason"],message="Buôn Ma Thuột cập nhật dự báo mưa. Khung khô ráo 09:00–12:00 trong bản tin sáng không còn phù hợp. Hãy kiểm tra và che phủ cà phê đang phơi.")
        if kind=="PRICE_CHANGE":
            payload=self.quote["priceChangeCandidate"]
        self.event=parse(json.dumps(dict(type=kind,regionId="dl-bmt",schemaVersion=1,isFixture=True,
            insightVersion=self.brief["version"],expiresAt=self.deadline.isoformat(),
            eventId=self.digest if kind=="DIGEST" else "dl-bmt:"+kind+":"+uuid4().hex,
            supersedesEventId=self.digest if fix else None,payload=payload)))

    def latest_weather(self, point, kind):
        return dict(isFixture=True, validTime=self.time, fetchedAt=self.time)
    def health(self, point, kind):
        return dict(isFixture=True,lastSuccessAt=self.time)
    def insight(self, region):
        return self.brief
    def price_pair(self, market, series, fixture):
        return tuple(self.prices)

def prepare(kind, recipient, now=None):
    now = now or datetime.now(timezone.utc)
    store=Sample(now,kind)
    sub=dict(active=True,consent=True,isTestRecipient=True,priceSeriesId="robusta-domestic",
             priceThresholdVndPerKg=80000,priceDirection="ABOVE",email=recipient)
    if not recipient_matches(store.event,sub,True):
        raise ValueError("Email hoặc ngưỡng chưa hợp lệ.")
    prepared=Worker(store,None,lambda:now,mode="test").prepare_delivery(store.event)
    if not prepared:
        raise ValueError("TV4 đã chặn bản tin do dữ liệu chưa đủ điều kiện.")
    subject,body=format_mail(store.event,sub,*prepared)
    return subject,body,store.deadline

def aws(*args):
    env=dict(os.environ,AWS_CLI_OUTPUT_ENCODING="UTF-8",AWS_MAX_ATTEMPTS="1",AWS_PAGER="")
    res=subprocess.run(["aws","--region","ap-southeast-1",
                        "--output","json",*args],capture_output=True,encoding="utf8",errors="replace",
                        timeout=25,env=env,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if res.returncode:
        raise RuntimeError(res.stderr.strip()[-380:])
    return json.loads(res.stdout)

def deliver(address, mail):
    sender=aws("lambda","get-function-configuration","--function-name","agripulse-int-notification-worker",
               "--query","Environment.Variables.SES_FROM")
    if not sender or aws("sesv2","get-email-identity","--email-identity",address,
                         "--query","VerificationStatus")!="SUCCESS":
        raise RuntimeError("Hãy xác minh email tại SES Singapore trước khi gửi.")
    if datetime.now(timezone.utc)>=mail[2]:
        raise RuntimeError("Bản xem trước đã hết hạn. Hãy chọn lại bản tin.")
    def field(s):
        return {"Data":s,"Charset":"UTF-8"}
    content={"Simple":{"Subject":field(mail[0]),"Body":{"Text":field(mail[1])}}}
    return aws("sesv2","send-email","--from-email-address",sender,
               "--destination",json.dumps({"ToAddresses":[address]}),
               "--content",json.dumps(content))["MessageId"]

def main():
    root=tk.Tk()
    root.title("AgriPulse   |   Demo thông báo")
    root.configure(bg="#f1f5ef")
    root.geometry("920x720")
    root.minsize(820,660)
    root.option_add("*Font","{Segoe UI} 11")
    panel=tk.Frame(root,bg="#f1f5ef")
    panel.pack(fill="both",expand=True,padx=32,pady=22)
    def label(text, size=11, color="#365749"):
        w=tk.Label(panel,text=text,anchor="w",justify="left",bg="#f1f5ef",fg=color,
                   font=("Segoe UI",size,"bold" if size>11 else "normal"),wraplength=790)
        w.pack(fill="x",pady=4)
        return w
    label("AGRIPULSE     /     BUÔN MA THUỘT      •      DỮ LIỆU MẪU",10)
    label("Minh họa thông báo nông vụ",21,"#144738")
    label("TV2 và TV4 chạy trên máy. Chỉ nút gửi mới liên hệ Amazon SES. Không ghi vào INT.",10)
    toolbar=tk.Frame(panel,bg="#f1f5ef")
    toolbar.pack(fill="x",pady=10)
    buttons={}
    note=label("",12)
    box=tk.Text(panel,height=10,wrap="word",bg="white",fg="#164538",relief="flat",padx=16,pady=12)
    box.pack(fill="both",expand=True,pady=6)
    box.tag_configure("subject",font=("Segoe UI",12,"bold"))
    label("Email đã xác minh của bạn tại SES Singapore",10)
    line=tk.Frame(panel,bg="#f1f5ef")
    line.pack(fill="x",pady=4)
    entry=tk.Entry(line,relief="solid",bd=1,show="•")
    entry.pack(side="left",fill="x",expand=True,ipady=8)
    result=label("Chưa gửi email.",10)
    pool=ThreadPoolExecutor(1)
    current={}
    sent_digest=set()
    def select(kind):
        mail=prepare(kind,"demo@example.com")
        current.update(kind=kind,mail=mail)
        for k,b in buttons.items():
            b.config(bg="#17634f" if k==kind else "#dce9df",fg="white" if k==kind else "#164538")
        note.config(text=notes[kind])
        box.config(state="normal")
        box.delete("1.0","end")
        box.insert("end",mail[0]+"\n\n","subject")
        box.insert("end",mail[1])
        box.config(state="disabled")
        result.config(text=kind+"   •   Bản xem trước, chưa gửi.")
    def sending():
        email=entry.get().strip().lower()
        if not EMAIL.fullmatch(email) or len(email)>254 or not email.isascii():
            return messagebox.showwarning("Người nhận","Nhập email của bạn đã được SES xác minh.")
        kind=current["kind"]
        mail=current["mail"]
        key=(email,(mail[2]-timedelta(minutes=45)).astimezone(VN).date())
        if kind=="CORRECTION" and key not in sent_digest:
            return messagebox.showinfo("Bản tin gốc","Gửi bản tin theo vùng tới cùng địa chỉ trước khi gửi đính chính trong phiên này.")
        if not messagebox.askyesno("Xác nhận gửi một thư thật",mail[0]+"\n\nGửi tới "+email+" qua SES?\nChỉ gửi tới hộp thư của bạn hoặc người đã đồng ý."):
            return
        result.config(text="Đang liên hệ SES Singapore…")
        controls=[*buttons.values(),entry,send]
        for control in controls: control.config(state="disabled")
        task=pool.submit(deliver,email,mail)
        def done():
            if not task.done():
                root.after(100,done)
                return
            for control in controls: control.config(state="normal")
            try:
                mid=task.result()
                if kind=="DIGEST": sent_digest.add(key)
                result.config(text="SES đã chấp nhận   •   MessageId  "+mid)
            except Exception as e:
                result.config(text="Chưa xác nhận gửi. Kiểm tra hộp thư trước khi thử lại.")
                messagebox.showerror("Amazon SES",str(e))
        done()
    for k,title in labels.items():
        b=tk.Button(toolbar,text=title,relief="flat",pady=9,command=lambda k=k:select(k))
        b.pack(side="left",expand=True,fill="x",padx=2)
        buttons[k]=b
    send=tk.Button(line,text="Gửi 1 email qua SES",command=sending,bg="#14533e",fg="white",relief="flat",padx=15,pady=7)
    send.pack(side="right",padx=6)
    select("DIGEST")
    root.mainloop()

if __name__=="__main__":
    main()
