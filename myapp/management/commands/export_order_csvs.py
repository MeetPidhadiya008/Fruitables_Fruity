from django.core.management.base import BaseCommand

from myapp.order_csv_sync import export_all_order_csvs


class Command(BaseCommand):
    help = "Generate or rebuild Daily, Monthly, and Yearly order CSV files in csv files/{daily,monthly,yearly}."

    def handle(self, *args, **options):
        summary = export_all_order_csvs(include_today=True)
        self.stdout.write(
            self.style.SUCCESS(
                f"Exported {summary['total_orders']} order(s) to {summary['root']} "
                f"(daily={summary['daily_count']}, monthly={summary['monthly_count']}, yearly={summary['yearly_count']})."
            )
        )
