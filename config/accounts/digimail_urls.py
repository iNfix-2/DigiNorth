from django.urls import path

from . import digimail, digimail_logout

app_name = 'hub'

urlpatterns = [
    path('', digimail.home, name='home'),
    path('digimail/', digimail.connections, name='digimail-settings'),
    path('digimail/link/', digimail.link, name='digimail-link'),
    path('digimail/sign-in/', digimail.sign_in, name='digimail-sign-in'),
    path('digimail/callback/', digimail.callback, name='digimail-callback'),
    path('digimail/backchannel-logout/', digimail_logout.backchannel_logout, name='digimail-backchannel-logout'),
    path('digimail/popup-status/', digimail.popup_status, name='digimail-popup-status'),
]
