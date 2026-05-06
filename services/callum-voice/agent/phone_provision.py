#!/usr/bin/env python3
"""
Twilio Phone Number Provisioning for LiveKit AI Sales Agent
"""
import os
from twilio.rest import Client
from twilio.base.exceptions import TwilioRestException

def provision_phone_number():
    """Provision a test phone number via Twilio"""
    
    # Get credentials from environment
    account_sid = os.getenv('TWILIO_ACCOUNT_SID')
    auth_token = os.getenv('TWILIO_AUTH_TOKEN')
    
    if not account_sid or not auth_token:
        print("❌ Missing Twilio credentials!")
        print("Set TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN environment variables")
        return None
    
    try:
        client = Client(account_sid, auth_token)
        
        # Search for available phone numbers (US)
        print("🔍 Searching for available phone numbers...")
        available_numbers = client.available_phone_numbers("US").local.list(
            limit=5,
            capabilities=["voice"]
        )
        
        if not available_numbers:
            print("❌ No phone numbers available")
            return None
        
        # Show available numbers
        print("\n📞 Available phone numbers:")
        for i, number in enumerate(available_numbers[:3], 1):
            print(f"  {i}. {number.friendly_name} ({number.phone_number})")
        
        # Buy the first available number
        selected_number = available_numbers[0]
        print(f"\n✅ Provisioning: {selected_number.phone_number}...")
        
        # Purchase the number
        incoming_phone_number = client.incoming_phone_numbers.create(
            phone_number=selected_number.phone_number,
            voice_url="https://sales-agent.ngrok.io/twilio/voice",  # Webhook URL
            voice_method="POST",
            friendly_name="AI Sales Agent - Test"
        )
        
        print(f"\n🎉 SUCCESS! Phone number provisioned:")
        print(f"   Number: {incoming_phone_number.phone_number}")
        print(f"   SID: {incoming_phone_number.sid}")
        print(f"   Status: Active")
        print(f"\n📋 Configuration:")
        print(f"   Voice URL: {incoming_phone_number.voice_url}")
        print(f"   Voice Method: POST")
        
        return {
            "phone_number": incoming_phone_number.phone_number,
            "sid": incoming_phone_number.sid,
            "voice_url": incoming_phone_number.voice_url
        }
        
    except TwilioRestException as e:
        print(f"❌ Twilio Error: {e.msg}")
        print(f"   Code: {e.code}")
        return None
    except Exception as e:
        print(f"❌ Error: {str(e)}")
        return None

if __name__ == "__main__":
    result = provision_phone_number()
    if result:
        print("\n✅ Phone number ready for testing!")
    else:
        print("\n⚠️  Provisioning failed - check credentials and try again")
