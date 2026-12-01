"""
The dataset for the defense demonstration: the showcase, plus the states the
demonstration guide needs that the showcase predates.

    python manage.py seed_defense              # content replaced, accounts reset
    python manage.py seed_defense --no-images  # faster; no photographs or covers

On top of seed_showcase this command:

  * resets every demo account to the password in the guide, active, not
    suspended, with a fresh password date so none expires mid-demo;
  * gives maria@boss.ph an earlier password (BossOld!2026) in her history,
    so the "a reused password is refused" step has something to refuse;
  * adds two open headlines (no writer) and two approved articles waiting
    for an issue;
  * leaves Issue #24 open with all its articles approved, so the designer
    can submit its layout, the editor approve it and the publisher close and
    publish it live;
  * gives subscriber@boss.ph a paid-up Monthly subscription with a payment
    history, and makes sure reader@boss.ph has none, so Subscribe works;
  * makes sure maintenance mode is off and every default category exists.

Run it the evening before. Dates are relative to the moment it runs.
"""
from datetime import date, timedelta
import secrets

from django.utils import timezone

from apps.accounts.models import ReaderProfile, User
from apps.common.management.commands import seed_showcase
from apps.editorial.models import Article, Category
from apps.issues.models import Issue
from apps.payments.models import Subscription, Transaction

S = Article.Status

PASSWORDS = {
    "editor@boss.ph": "editor1234", "publisher@boss.ph": "publish1234",
    "designer@boss.ph": "design1234", "admin@boss.ph": "admin1234",
    "maria@boss.ph": "writer1234", "teo@boss.ph": "writer1234",
    "bea@boss.ph": "writer1234", "rafa@boss.ph": "writer1234",
    "reader@boss.ph": "reader1234", "subscriber@boss.ph": "reader1234",
}
OLD_PASSWORD = "BossOld!2026"

seed_showcase.STORIES.update({
    "open_ev": ("Can the Philippines Charge Its Jeepneys?", "Innovation",
        "Electric public transport is arriving route by route. Who pays for the chargers?",
        []),
    "open_coffee": ("Batangas Barako's Second Wind", "Business",
        "A bitter local coffee is finding fans among third-wave roasters.",
        []),
    "await_ai": ("The Newsroom Robots Are Already Here", "Tech",
        "Philippine media houses are testing AI tools quietly. Their editors set the rules.",
        ["Three Manila newsrooms now use AI for transcripts, headline variants and first-pass translation, and none of them publishes a word without an editor.",
         "The rules are short: disclose, verify, and never let a tool invent a quote. Breaking them has already cost one outlet a correction on its front page.",
         "The larger question is who trains the next generation of copy editors if the machines take the drudgery that used to teach them."]),
    "await_mrt": ("Living on the MRT Line", "Life",
        "Condominiums are rising beside every station. Commuters are deciding what a home is worth.",
        ["Developers have priced proximity to the rail line as the new view, and buyers are paying a premium for a ten-minute walk to the platform.",
         "Residents describe trading floor area for hours of their week back, a bargain that holds until the trains stop running on time.",
         "Planners warn that housing alone does not make a transit neighbourhood: the schools, clinics and markets have not followed the towers."]),
})


class Command(seed_showcase.Command):
    help = "The showcase plus the states the defense demonstration needs."

    def handle(self, *args, **opts):
        self.accounts()
        super().handle(*args, **opts)
        self.stdout.write(self.style.MIGRATE_HEADING("\nDefense additions:"))
        self.categories()
        self.open_headlines()
        self.awaiting_issue()
        self.issue_24_open()
        self.subscriptions()
        self.platform()
        self.stdout.write(self.style.SUCCESS(
            "\nDefense data ready. Sign in with the passwords in the guide."))

    # ------------------------------------------------------------- accounts

    def accounts(self):
        for email, password in PASSWORDS.items():
            u = User.objects.filter(email=email).first()
            if not u:
                continue
            if email == "maria@boss.ph":
                u.set_password(OLD_PASSWORD)     # recorded in her history on save
                u.save()
            u.set_password(password)
            u.is_active = True
            u.is_suspended = False
            u.must_reset_password = False
            u.save()
        self.stdout.write("Accounts reset to the guide's passwords; none suspended or expiring.")

    # ------------------------------------------------------------ additions

    def categories(self):
        names = set(Article.objects.exclude(category="").values_list("category", flat=True))
        names |= {"Business", "Tech", "Life", "Innovation", "Leadership"}
        made = 0
        for n in sorted(names):
            if not Category.objects.filter(name__iexact=n).exists():
                Category.objects.create(name=n, created_by=self.editor)
                made += 1
        Category.objects.filter(name__in=names).update(is_active=True)
        self.stdout.write(f"  Categories: {Category.objects.filter(is_active=True).count()} active ({made} added)")

    def open_headlines(self):
        for key, days in (("open_ev", 2), ("open_coffee", 1)):
            title, category, excerpt, _ = seed_showcase.STORIES[key]
            a = Article.objects.create(
                title=title, category=category, excerpt=excerpt, body="",
                writer=None, editor=None, assigned_by=self.editor, status=S.OPEN,
                brief=f"{excerpt} Find the angle, then we choose who writes it.",
                deadline=date.today() + timedelta(days=14),
            )
            Article.objects.filter(pk=a.pk).update(created_at=self.days_ago(days))
        self.stdout.write("  2 open headlines waiting for a writer")

    def awaiting_issue(self):
        for n, (key, writer) in enumerate((("await_ai", self.bea), ("await_mrt", self.maria))):
            created = self.days_ago(12 - n * 2)
            a = self.article(key, writer, S.APPROVED, created, premium=True)
            self.version(a, 1, created + timedelta(days=4))
            self.evaluate(a, 79 + n * 6, created + timedelta(days=4))
        self.stdout.write("  2 approved articles waiting for an issue (schedule one live)")

    def issue_24_open(self):
        i = Issue.objects.filter(number=24).first()
        if i and i.status == Issue.Status.COMPILED and not i.approved_design:
            Issue.objects.filter(pk=i.pk).update(status=Issue.Status.PLANNING, closed_at=None,
                                                 closed_by=None, reopen_reason="")
            self.stdout.write("  #24 The Food Issue: open, all articles approved, no layout yet "
                              "(designer uploads, editor approves, publisher closes and publishes)")

    def subscriptions(self):
        now = timezone.now()
        if self.reader:
            Transaction.objects.filter(reader=self.reader).delete()
            Subscription.objects.filter(reader=self.reader).delete()
            p, _ = ReaderProfile.objects.get_or_create(user=self.reader)
            p.tier = ReaderProfile.Tier.FREE
            p.subscription_started_at = None
            p.subscription_renews_at = None
            p.save()
        if self.subscriber:
            Transaction.objects.filter(reader=self.subscriber).delete()
            Subscription.objects.filter(reader=self.subscriber).delete()
            start = now - timedelta(days=72)
            end = start + timedelta(days=90)          # three months paid, 18 days left
            sub = Subscription.objects.create(
                reader=self.subscriber, plan="MONTHLY", status=Subscription.Status.ACTIVE,
                provider_subscription_id=f"novus-{secrets.token_hex(12)}",
                current_period_start=start, current_period_end=end)
            payments = [(72, "gcash", "SUCCEEDED"), (43, "maya", "FAILED"),
                        (42, "gcash", "SUCCEEDED"), (13, "card", "SUCCEEDED")]
            for ago, method, status in payments:
                when = now - timedelta(days=ago)
                Transaction.objects.create(
                    subscription=sub, reader=self.subscriber,
                    provider_transaction_id=f"pi_seed_{secrets.token_hex(8)}",
                    reference=f"NV-{secrets.token_hex(4).upper()}",
                    kind=Transaction.Kind.PAYMENT, status=status, plan="MONTHLY",
                    amount_cents=19_900, currency="PHP", payment_method=method,
                    failure_code="" if status == "SUCCEEDED" else "insufficient_funds",
                    raw_payload={"seeded": True}, occurred_at=when)
            p, _ = ReaderProfile.objects.get_or_create(user=self.subscriber)
            p.tier = ReaderProfile.Tier.SUBSCRIBER
            p.subscription_started_at = start
            p.subscription_renews_at = end
            p.save()
        self.stdout.write("  subscriber@boss.ph: Monthly, paid up to 18 days from now, 4 payments; "
                          "reader@boss.ph: free, ready to subscribe")

    def platform(self):
        from apps.platform.models import PlatformSetting
        s = PlatformSetting.objects.first()
        if s and s.maintenance_mode:
            s.maintenance_mode = False
            s.save()
        self.stdout.write("  Maintenance mode off")
