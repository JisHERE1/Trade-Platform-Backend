from fastapi import FastAPI, Depends, HTTPException, status, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from pydantic import BaseModel, EmailStr
from typing import List, Optional, Dict, Any
from datetime import datetime
import json
import hmac
import hashlib
import os

from database import get_db, init_db
from models import (
    Trader, Customer, Message, Job,
    MessageChannel, MessageDirection, JobStatus
)
from auth import (
    get_password_hash, verify_password, create_access_token,
    get_current_trader
)
from ai_service import AIService
from messaging_tools import MessagingTools
from rag_service import RAGService

app = FastAPI(
    title="UK Trade Assistant Platform - Stage 4",
    description="Webhook-driven AI automation with trader-in-the-loop",
    version="1.0.0"
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# WebSocket connection manager for real-time dashboard updates
class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[int, WebSocket] = {}
    
    async def connect(self, trader_id: int, websocket: WebSocket):
        await websocket.accept()
        self.active_connections[trader_id] = websocket
    
    def disconnect(self, trader_id: int):
        if trader_id in self.active_connections:
            del self.active_connections[trader_id]
    
    async def send_message(self, trader_id: int, message: dict):
        if trader_id in self.active_connections:
            try:
                await self.active_connections[trader_id].send_json(message)
            except:
                self.disconnect(trader_id)

manager = ConnectionManager()


# ============== Pydantic Models ==============

class TraderRegister(BaseModel):
    business_name: str
    trade_type: str
    email: EmailStr
    password: str
    phone: Optional[str] = None
    gdpr_agreed: bool


class TraderLogin(BaseModel):
    email: EmailStr
    password: str


class SendMessageRequest(BaseModel):
    message_id: int  # The inbound message ID trader is replying to
    content: str
    used_ai_suggestion: bool  # Did trader use AI or type manually?
    edited_ai: bool = False  # Did trader edit the AI suggestion?


# ============== Webhook Endpoints ==============

@app.post("/webhook/whatsapp")
async def whatsapp_webhook(request: Request, db: Session = Depends(get_db)):
    """
    WhatsApp webhook endpoint
    Receives messages from WhatsApp Business API
    """
    body = await request.json()
    
    # Verify webhook (Meta requires this)
    if "object" in body and body["object"] == "whatsapp_business_account":
        try:
            # Extract message data
            entry = body["entry"][0]
            changes = entry["changes"][0]
            value = changes["value"]
            
            # Only process messages (not statuses)
            if "messages" not in value:
                return {"status": "ok"}
            
            message_data = value["messages"][0]
            
            # Extract details
            from_number = message_data["from"]
            message_text = message_data.get("text", {}).get("body", "")
            message_id = message_data["id"]
            timestamp = message_data["timestamp"]
            
            # Get phone number ID (which trader account)
            phone_number_id = value["metadata"]["phone_number_id"]
            
            # Find trader by WhatsApp phone number ID
            trader = db.query(Trader).filter(
                Trader.whatsapp_phone_number == phone_number_id
            ).first()
            
            if not trader:
                return {"status": "trader_not_found"}
            
            # Find or create customer
            customer = db.query(Customer).filter(
                Customer.trader_id == trader.id,
                Customer.whatsapp_id == from_number
            ).first()
            
            if not customer:
                customer = Customer(
                    trader_id=trader.id,
                    whatsapp_id=from_number,
                    phone=from_number,
                    name="Unknown"  # Will be updated when trader replies
                )
                db.add(customer)
                db.commit()
                db.refresh(customer)
            
            # Update last contact
            customer.last_contact = datetime.utcnow()
            
            # Handle images
            images = []
            if "image" in message_data:
                images.append({
                    'id': message_data["image"]["id"],
                    'mime_type': message_data["image"]["mime_type"]
                })
            
            # Store inbound message
            inbound_msg = Message(
                trader_id=trader.id,
                customer_id=customer.id,
                channel=MessageChannel.WHATSAPP,
                direction=MessageDirection.INBOUND,
                content=message_text,
                images=images if images else None,
                platform_message_id=message_id,
                sender_platform_id=from_number,
                read_by_trader=False
            )
            
            db.add(inbound_msg)
            db.commit()
            db.refresh(inbound_msg)
            
            # Send real-time update to trader's dashboard via WebSocket
            await manager.send_message(trader.id, {
                'type': 'new_message',
                'message': {
                    'id': inbound_msg.id,
                    'customer_id': customer.id,
                    'customer_name': customer.name,
                    'content': message_text,
                    'channel': 'whatsapp',
                    'images': images,
                    'created_at': inbound_msg.created_at.isoformat()
                }
            })
            
            return {"status": "received"}
            
        except Exception as e:
            print(f"WhatsApp webhook error: {str(e)}")
            return {"status": "error", "message": str(e)}
    
    return {"status": "ok"}


@app.get("/webhook/whatsapp")
async def whatsapp_webhook_verify(request: Request):
    """Verify WhatsApp webhook (Meta requirement)"""
    mode = request.query_params.get("hub.mode")
    token = request.query_params.get("hub.verify_token")
    challenge = request.query_params.get("hub.challenge")
    
    verify_token = os.getenv("WHATSAPP_VERIFY_TOKEN")
    
    if mode == "subscribe" and token == verify_token:
        return int(challenge)
    
    raise HTTPException(status_code=403, detail="Verification failed")


@app.post("/webhook/facebook")
async def facebook_webhook(request: Request, db: Session = Depends(get_db)):
    """
    Facebook Messenger webhook endpoint
    """
    body = await request.json()
    
    if "object" in body and body["object"] == "page":
        try:
            entry = body["entry"][0]
            messaging = entry["messaging"][0]
            
            # Only process messages
            if "message" not in messaging:
                return {"status": "ok"}
            
            sender_id = messaging["sender"]["id"]
            recipient_id = messaging["recipient"]["id"]  # Page ID
            message_text = messaging["message"].get("text", "")
            message_id = messaging["message"]["mid"]
            
            # Find trader by Facebook page ID
            trader = db.query(Trader).filter(
                Trader.facebook_page_id == recipient_id
            ).first()
            
            if not trader:
                return {"status": "trader_not_found"}
            
            # Find or create customer
            customer = db.query(Customer).filter(
                Customer.trader_id == trader.id,
                Customer.facebook_id == sender_id
            ).first()
            
            if not customer:
                customer = Customer(
                    trader_id=trader.id,
                    facebook_id=sender_id,
                    name="Unknown"
                )
                db.add(customer)
                db.commit()
                db.refresh(customer)
            
            customer.last_contact = datetime.utcnow()
            
            # Store inbound message
            inbound_msg = Message(
                trader_id=trader.id,
                customer_id=customer.id,
                channel=MessageChannel.FACEBOOK,
                direction=MessageDirection.INBOUND,
                content=message_text,
                platform_message_id=message_id,
                sender_platform_id=sender_id,
                read_by_trader=False
            )
            
            db.add(inbound_msg)
            db.commit()
            db.refresh(inbound_msg)
            
            # Real-time update
            await manager.send_message(trader.id, {
                'type': 'new_message',
                'message': {
                    'id': inbound_msg.id,
                    'customer_id': customer.id,
                    'customer_name': customer.name,
                    'content': message_text,
                    'channel': 'facebook',
                    'created_at': inbound_msg.created_at.isoformat()
                }
            })
            
            return {"status": "received"}
            
        except Exception as e:
            print(f"Facebook webhook error: {str(e)}")
            return {"status": "error", "message": str(e)}
    
    return {"status": "ok"}


@app.get("/webhook/facebook")
async def facebook_webhook_verify(request: Request):
    """Verify Facebook webhook"""
    mode = request.query_params.get("hub.mode")
    token = request.query_params.get("hub.verify_token")
    challenge = request.query_params.get("hub.challenge")
    
    verify_token = os.getenv("FACEBOOK_VERIFY_TOKEN")
    
    if mode == "subscribe" and token == verify_token:
        return int(challenge)
    
    raise HTTPException(status_code=403, detail="Verification failed")


# ============== Auth Endpoints ==============

@app.post("/api/auth/register")
async def register_trader(data: TraderRegister, db: Session = Depends(get_db)):
    """Register new trader"""
    if not data.gdpr_agreed:
        raise HTTPException(status_code=400, detail="GDPR agreement required")
    
    existing = db.query(Trader).filter(Trader.email == data.email).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    trader = Trader(
        business_name=data.business_name,
        trade_type=data.trade_type,
        email=data.email,
        phone=data.phone,
        hashed_password=get_password_hash(data.password),
        gdpr_agreed=True,
        data_consent_given=True,
        data_consent_date=datetime.utcnow()
    )
    
    db.add(trader)
    db.commit()
    db.refresh(trader)
    
    access_token = create_access_token(data={"sub": trader.email})
    
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "trader": {
            "id": trader.id,
            "business_name": trader.business_name,
            "email": trader.email
        }
    }


@app.post("/api/auth/login")
async def login_trader(data: TraderLogin, db: Session = Depends(get_db)):
    """Login trader"""
    trader = db.query(Trader).filter(Trader.email == data.email).first()
    if not trader or not verify_password(data.password, trader.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    access_token = create_access_token(data={"sub": trader.email})
    
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "trader": {
            "id": trader.id,
            "business_name": trader.business_name,
            "email": trader.email
        }
    }


# ============== Message Endpoints ==============

@app.get("/api/messages/inbox")
async def get_inbox(
    unread_only: bool = False,
    trader: Trader = Depends(get_current_trader),
    db: Session = Depends(get_db)
):
    """Get inbox messages"""
    query = db.query(Message).filter(
        Message.trader_id == trader.id,
        Message.direction == MessageDirection.INBOUND
    )
    
    if unread_only:
        query = query.filter(Message.read_by_trader == False)
    
    messages = query.order_by(Message.created_at.desc()).limit(50).all()
    
    return {
        'messages': [
            {
                'id': m.id,
                'customer_id': m.customer_id,
                'customer_name': m.customer.name,
                'content': m.content,
                'channel': m.channel.value,
                'images': m.images,
                'read': m.read_by_trader,
                'created_at': m.created_at.isoformat()
            }
            for m in messages
        ]
    }


@app.post("/api/messages/{message_id}/ai-suggest")
async def get_ai_suggestion(
    message_id: int,
    trader: Trader = Depends(get_current_trader),
    db: Session = Depends(get_db)
):
    """
    Get AI suggestion for replying to a message
    This is the AI SUGGEST REPLY button
    """
    message = db.query(Message).filter(
        Message.id == message_id,
        Message.trader_id == trader.id
    ).first()
    
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")
    
    # Generate AI suggestion with RAG
    result = await AIService.generate_suggestion(
        trader_id=trader.id,
        customer_id=message.customer_id,
        message_content=message.content,
        images=message.images or [],
        db=db,
        provider=trader.ai_provider
    )
    
    if not result['success']:
        raise HTTPException(status_code=500, detail=result.get('error'))
    
    return {
        'suggestion': result['suggestion'],
        'tokens_used': result['tokens_used'],
        'processing_time_ms': result['processing_time_ms']
    }


@app.post("/api/messages/send")
async def send_reply(
    data: SendMessageRequest,
    trader: Trader = Depends(get_current_trader),
    db: Session = Depends(get_db)
):
    """
    Send reply to customer
    This is called after trader clicks SEND (for both AI and manual replies)
    """
    # Get original inbound message
    original_msg = db.query(Message).filter(
        Message.id == data.message_id,
        Message.trader_id == trader.id
    ).first()
    
    if not original_msg:
        raise HTTPException(status_code=404, detail="Original message not found")
    
    customer = original_msg.customer
    
    # Determine recipient ID based on channel
    if original_msg.channel == MessageChannel.WHATSAPP:
        recipient_id = customer.whatsapp_id
        access_token = trader.whatsapp_api_key
    elif original_msg.channel == MessageChannel.FACEBOOK:
        recipient_id = customer.facebook_id
        access_token = trader.facebook_access_token
    elif original_msg.channel == MessageChannel.EMAIL:
        recipient_id = customer.email
        access_token = None
    
    # Send via messaging tools
    send_result = await MessagingTools.send_message(
        channel=original_msg.channel,
        recipient_id=recipient_id,
        content=data.content,
        access_token=access_token,
        trader_email=trader.email
    )
    
    if not send_result['success']:
        raise HTTPException(status_code=500, detail=send_result.get('error'))
    
    # Store outbound message
    outbound_msg = Message(
        trader_id=trader.id,
        customer_id=customer.id,
        channel=original_msg.channel,
        direction=MessageDirection.OUTBOUND,
        content=data.content,
        ai_suggested=data.used_ai_suggestion,
        trader_edited_ai=data.edited_ai if data.used_ai_suggestion else False,
        manual_reply=not data.used_ai_suggestion,
        platform_message_id=send_result.get('message_id'),
        sent_at=datetime.utcnow()
    )
    
    db.add(outbound_msg)
    
    # Mark original as read
    original_msg.read_by_trader = True
    original_msg.read_at = datetime.utcnow()
    
    db.commit()
    
    return {
        'success': True,
        'message_id': outbound_msg.id
    }


# ============== WebSocket Endpoint ==============

@app.websocket("/ws/{trader_id}")
async def websocket_endpoint(websocket: WebSocket, trader_id: int):
    """
    WebSocket connection for real-time dashboard updates
    """
    await manager.connect(trader_id, websocket)
    try:
        while True:
            # Keep connection alive
            data = await websocket.receive_text()
            # Optionally handle ping/pong or other messages
    except WebSocketDisconnect:
        manager.disconnect(trader_id)


# ============== Startup ==============

@app.on_event("startup")
async def startup_event():
    init_db()
    print("✅ Stage 4 Platform - Webhook architecture ready")


@app.get("/")
async def root():
    return {
        "message": "UK Trade Assistant Platform - Stage 4",
        "architecture": "Webhook-driven with trader-in-the-loop",
        "status": "operational"
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
