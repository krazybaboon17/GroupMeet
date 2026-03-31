import reflex as rx

config = rx.Config(
    app_name="GroupMeet",
    plugins=[
        rx.plugins.SitemapPlugin(),
        rx.plugins.TailwindV4Plugin(),
    ]
)