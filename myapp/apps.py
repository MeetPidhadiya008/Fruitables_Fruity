from django.apps import AppConfig


class MyappConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'myapp'

    def ready(self):
        from django.conf import settings
        from django.db.models.signals import post_delete, post_save
        from .models import Order
        from .order_csv_sync import _order_local_dt, schedule_order_csv_sync, schedule_order_csv_sync_for_date

        def _on_order_saved(sender, instance, raw=False, **kwargs):
            if raw or not instance.id or not getattr(settings, "ENABLE_ORDER_CSV_SYNC", False):
                return
            schedule_order_csv_sync(instance.id)

        def _on_order_deleted(sender, instance, **kwargs):
            if not getattr(settings, "ENABLE_ORDER_CSV_SYNC", False):
                return
            local_date = _order_local_dt(instance).date()
            schedule_order_csv_sync_for_date(local_date)

        post_save.connect(_on_order_saved, sender=Order, dispatch_uid="fruitables_order_csv_save")
        post_delete.connect(_on_order_deleted, sender=Order, dispatch_uid="fruitables_order_csv_delete")
