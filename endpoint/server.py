import socket
import struct
import numpy as np
import torch
import torch.nn as nn
from collections import OrderedDict
import time
import torch.nn.functional as F
import signal
import sys
import threading
import queue
import psutil
import gc
from collections import deque
import logging

class Flatten(nn.Module):
    def forward(self, x):
        return x.view(x.size(0), -1)

class ChannelAttention(nn.Module):
    def __init__(self, input_channels, reduction_ratio=16):
        super(ChannelAttention, self).__init__()
        self.input_channels = input_channels
        self.avg_pool = nn.AdaptiveAvgPool2d(1)
        self.max_pool = nn.AdaptiveMaxPool2d(1)
        self.mlp = nn.Sequential(
                    Flatten(),
                    nn.Linear(input_channels, input_channels//reduction_ratio),
                    nn.ReLU(),
                    nn.Linear(input_channels//reduction_ratio, input_channels))

    def forward(self, x):
        avg_values = self.avg_pool(x)
        max_values = self.max_pool(x)
        out = self.mlp(avg_values) + self.mlp(max_values)
        scale = x * torch.sigmoid(out).unsqueeze(2).unsqueeze(3).expand_as(x)
        return scale

class SpatialAttention(nn.Module):
    def __init__(self):
        super(SpatialAttention, self).__init__()
        self.conv = nn.Conv2d(in_channels=2, out_channels=1, kernel_size=7, stride=1, padding=3)
        self.bn = nn.BatchNorm2d(1)

    def forward(self, x):
        avg_out = torch.mean(x, dim=1, keepdim=True)
        max_out, _ = torch.max(x, dim=1, keepdim=True)
        out = torch.cat([avg_out, max_out], dim=1)
        out = self.bn(self.conv(out))
        scale = x * torch.sigmoid(out)
        return scale

class CBAM(nn.Module):
    def __init__(self, input_channels, reduction_ratio=16):
        super(CBAM, self).__init__()
        self.channel_att = ChannelAttention(input_channels, reduction_ratio=reduction_ratio)
        self.spatial_att = SpatialAttention()

    def forward(self, x):
        out = self.channel_att(x)
        out = self.spatial_att(out)
        return out

class Up(nn.Module):
    def __init__(self, in_channels, out_channels, norm_layer=nn.BatchNorm2d):
        super(Up, self).__init__()
        activation = nn.ReLU(True)
        self.upsample = nn.Sequential(
            nn.ConvTranspose2d(in_channels, out_channels, kernel_size=3, stride=2, padding=1, output_padding=1), 
            norm_layer(out_channels), 
            activation
        )
        self.conv = nn.Sequential(
            nn.Conv2d(out_channels * 2, out_channels, kernel_size=3, padding=1), 
            norm_layer(out_channels), 
            activation, 
            nn.Conv2d(out_channels, out_channels, kernel_size=3, padding=1), 
            norm_layer(out_channels), 
            activation
        )

    def forward(self, x1, x2):
        x1 = self.upsample(x1)
        x = self.conv(torch.cat([x2, x1], dim=1))
        return x

class IntermediateLayerGetter(nn.ModuleDict):
    def __init__(self, model: nn.Module, return_layers: dict) -> None:
        if not set(return_layers).issubset([name for name, _ in model.named_children()]):
            raise ValueError("return_layers are not present in model")
        orig_return_layers = return_layers
        return_layers = {str(k): str(v) for k, v in return_layers.items()}
        layers = OrderedDict()
        for name, module in model.named_children():
            layers[name] = module
            if name in return_layers:
                del return_layers[name]
            if not return_layers:
                break

        super().__init__(layers)
        self.return_layers = orig_return_layers

    def forward(self, x):
        out = OrderedDict()
        for name, module in self.items():
            x = module(x)
            if name in self.return_layers:
                out_name = self.return_layers[name]
                out[out_name] = x
        return x, out

class AttGenerator_ResNet50_SkipCon(nn.Module):
    def __init__(self, input_channels=10, norm_layer=nn.BatchNorm2d, fpn_feature='decoder'):
        super(AttGenerator_ResNet50_SkipCon, self).__init__()        
        from torchvision.models import resnet50, ResNet50_Weights
        
        backbone = resnet50(weights=ResNet50_Weights.IMAGENET1K_V1)
        
        new_conv1 = nn.Conv2d(input_channels, 64, kernel_size=7, stride=2, padding=3, bias=False)
        backbone.conv1 = new_conv1
        self.encoder = IntermediateLayerGetter(backbone, return_layers={"conv1": 'feat', "layer1": 'feat0', "layer2": 'feat1', "layer3": 'feat2', "layer4": 'feat3'})

        assert fpn_feature == 'encoder' or fpn_feature == 'decoder'
        self.fpn_feature = fpn_feature
        self.ngf = 64
        self.n_downsampling = 5
        self.output_nc = 3
        for i in range(self.n_downsampling - 1):
            mult = 2**(self.n_downsampling - i)
            setattr(self, 'upsample_'+str(i), Up(self.ngf * mult, int(self.ngf * mult / 2) if i!=self.n_downsampling-2 else self.ngf))
            setattr(self, 'cbam_'+str(i), CBAM(self.ngf * mult))
        setattr(self, 'cbam_'+str(self.n_downsampling-1), CBAM(self.ngf))
        
        self.final_upsample = nn.Sequential(
            nn.ConvTranspose2d(self.ngf, self.ngf // 2, kernel_size=3, stride=2, padding=1, output_padding=1), 
            norm_layer(self.ngf // 2), 
            nn.ReLU(True), 
            nn.ReflectionPad2d(3), 
            nn.Conv2d(self.ngf // 2, self.output_nc, kernel_size=7, padding=0), 
            nn.Tanh()
        )
            
    def forward(self, input):
        x, features = self.encoder(input)
        cbam = getattr(self, 'cbam_0')
        x = cbam(x)
        for i in range(self.n_downsampling - 1):
            model = getattr(self, 'upsample_'+str(i))
            feature_key = 'feat' + (str(self.n_downsampling-i-3) if self.n_downsampling-i-3>=0 else '')
            cbam = getattr(self, 'cbam_'+str(i+1))
            feat = cbam(features[feature_key])
            x = model(x, feat)
            if self.fpn_feature == 'decoder':
                features[feature_key] = x
            elif self.fpn_feature == 'encoder':
                features[feature_key] = feat
        x = self.final_upsample(x)
        del features['feat']
        return x
    
CHUNK_SIZE = 1024 * 1024 * 64
SOCKET_SIZE = 1024 * 1024 * 512

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class StreamingInferenceServer:
    def __init__(self, model_path_ir='saved_models/20_net_G.pth', model_path_ir_vis='saved_models/15_net_G.pth', 
                 port=8080, batch_size=4):
        self.port = port
        self.batch_size = batch_size
        self.fact = 1024
        self.scaling_factor = 0.69/2
        self.ir_microns_per_pixel = 2.0
        
        # Initialize models
        self.device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
        
        # Load IR model (10 channels)
        self.netG_ir = AttGenerator_ResNet50_SkipCon(input_channels=10)
        self.netG_ir.load_state_dict(torch.load(model_path_ir))
        self.netG_ir.to(self.device)
        self.netG_ir.eval()
        
        # Load IR+VIS model (13 channels)
        self.netG_ir_vis = AttGenerator_ResNet50_SkipCon(input_channels=13)
        self.netG_ir_vis.load_state_dict(torch.load(model_path_ir_vis))
        self.netG_ir_vis.to(self.device)
        self.netG_ir_vis.eval()
        
        torch.set_grad_enabled(False)

        # Initialize queueing system
        self.inference_queue = queue.Queue()
        self.inference_lock = threading.Lock()
        self.active_clients = 0
        self.client_lock = threading.Lock()

        print(f"Models loaded on {self.device}")
        print(f"Server listening on port {self.port}")
        print(f"IR fixed at {self.ir_microns_per_pixel} microns per pixel")
        print(f"Using chunk size: {CHUNK_SIZE//1024}KB")
    
    def signal_handler(self, signum, frame):
        """Handle Ctrl+C gracefully"""
        print("\nReceived interrupt signal. Shutting down server...")
        sys.exit(0)

    def recv_exact(self, conn, size):
        """Receive exactly 'size' bytes from the connection"""
        data = b''
        while len(data) < size:
            try:
                chunk = conn.recv(size - len(data))
                if not chunk:
                    raise ConnectionError("Connection closed unexpectedly")
                data += chunk
            except socket.timeout:
                raise TimeoutError(f"Timeout waiting for {size} bytes")
            except socket.error as e:
                raise ConnectionError(f"Socket error: {e}")
        return data

    def receive_stream_data(self, conn, include_metadata=False):
        """Receive streaming data from connection with improved error handling"""
        
        
        try:
            if include_metadata:
                # VIS data - has microns_per_pixel metadata
                header_size = 3 * 4 + 4  # 3 uint32 + 1 float32
                print("Waiting for VIS metadata header...")
                
                header_data = self.recv_exact(conn, header_size)
                height, width, bands = struct.unpack('!III', header_data[:12])
                microns_per_pixel = struct.unpack('!f', header_data[12:16])[0]
                print(f"Receiving VIS data: {height}x{width}x{bands}, {microns_per_pixel:.2f} microns/pixel")
                
                start = time.time()
                # VIS data is uint8 (1 byte per value)
                data_size = height * width * bands * 1
                data_type = np.uint8
                struct_format = f'!{height * width * bands}B'  # unsigned char
                print(f"Expecting {data_size} bytes of VIS data (uint8)...")
                
            else:
                # IR data - no metadata, uses default microns_per_pixel
                header_size = 3 * 4  # 3 uint32 values
                print("Waiting for IR standard header...")
                
                header_data = self.recv_exact(conn, header_size)
                height, width, bands = struct.unpack('!III', header_data)
                microns_per_pixel = self.ir_microns_per_pixel
                print(f"Receiving IR data: {height}x{width}x{bands}, {microns_per_pixel:.2f} microns/pixel (IR default)")
                
                start = time.time()
                # IR data is float32 (4 bytes per value)
                data_size = height * width * bands * 4
                data_type = np.float32
                struct_format = f'!{height * width * bands}f'  # float
                print(f"Expecting {data_size} bytes of IR data (float32)...")
            
            if height <= 0 or width <= 0 or bands <= 0:
                raise ValueError(f"Invalid dimensions: {height}x{width}x{bands}")
            
            # Receive image data
            image_data = self.recv_exact(conn, data_size)
            
            transfer_time = time.time() - start
            throughput = (data_size / (1024*1024)) / transfer_time if transfer_time > 0 else 0
            print(f"Received {len(image_data)} bytes in {transfer_time:.2f} seconds ({throughput:.1f}MB/s)")
            
            # Convert to numpy array based on data type
            if include_metadata:
                # VIS data - uint8, no need to unpack with struct
                img_array = np.frombuffer(image_data, dtype=np.uint8).reshape(height, width, bands)
                # Convert uint8 to float32 for processing (normalize to 0-1)
                img_array = img_array.astype(np.float32) / 255.0
            else:
                # IR data - float32, unpack with struct
                flat_data = struct.unpack(struct_format, image_data)
                img_array = np.array(flat_data, dtype=np.float32).reshape(height, width, bands)
            
            # Convert to torch tensor (bands, height, width)
            img_tensor = torch.from_numpy(img_array).permute(2, 0, 1).float()
            
            return img_tensor, microns_per_pixel
            
        except (TimeoutError, ConnectionError, struct.error) as e:
            print(f"Error during data reception: {e}")
            raise
        except Exception as e:
            print(f"Unexpected error during data reception: {e}")
            raise
    
    def send_result(self, conn, result):
        """Send result using raw binary data with global CHUNK_SIZE - always uint8"""
        try:
            height, width, channels = result.shape
            
            # Send header: height, width, channels
            header = struct.pack('!III', height, width, channels)
            conn.sendall(header)
            
            # Convert result to bytes (result is already uint8)
            result_bytes = result.tobytes()
            data_size = len(result_bytes)
            
            # Send data size
            size_header = struct.pack('!Q', data_size)
            conn.sendall(size_header)
            
            # Send data in chunks using global CHUNK_SIZE
            total_sent = 0
            while total_sent < data_size:
                chunk_end = min(total_sent + CHUNK_SIZE, data_size)
                chunk = result_bytes[total_sent:chunk_end]
                conn.sendall(chunk)
                total_sent += len(chunk)
            
            print(f"Sent {total_sent} bytes (uint8) successfully using {CHUNK_SIZE//1024}KB chunks")
            return True
            
        except Exception as e:
            print(f"Error sending result: {e}")
            return False

    def handle_client_persistent(self, conn, addr):
        """Handle client with persistent connection using robust protocol"""
        with self.client_lock:
            self.active_clients += 1
            client_id = self.active_clients
        
        print(f"Persistent connection from {addr} (Client {client_id})")
        print(f"Active clients: {self.active_clients}")
        
        conn.settimeout(500)
        
        try:
            while True:
                try:
                    print(f"\n[Client {client_id}] Waiting for model type...")
                    model_type_data = self.recv_exact(conn, 4)
                    model_type = struct.unpack('!I', model_type_data)[0]
                    print(f"[Client {client_id}] Model type: {model_type}")
                    
                    if model_type not in [0, 1]:
                        print(f"[Client {client_id}] Invalid model type: {model_type}")
                        break
                    
                    print(f"[Client {client_id}] Receiving IR data...")
                    ir_data, ir_microns = self.receive_stream_data(conn, include_metadata=False)
                    
                    vis_data = None
                    vis_microns = self.ir_microns_per_pixel
                    
                    if model_type == 1:
                        print(f"[Client {client_id}] Receiving VIS data...")
                        vis_data, vis_microns = self.receive_stream_data(conn, include_metadata=True)
                    
                    # Queue the inference request
                    print(f"[Client {client_id}] Queuing inference request...")
                    result = self.queue_inference(ir_data, vis_data, vis_microns, model_type, client_id)
                    
                    print(f"[Client {client_id}] Sending result...")
                    self.send_result(conn, result)
                    print(f"[Client {client_id}] Result sent successfully")
                    
                except TimeoutError:
                    print(f"[Client {client_id}] Connection timed out, waiting for next request...")
                    continue
                except ConnectionError as e:
                    print(f"[Client {client_id}] Connection error: {e}")
                    break
                except Exception as e:
                    print(f"[Client {client_id}] Error processing request: {e}")
                    import traceback
                    traceback.print_exc()
                    break
                    
        except Exception as e:
            print(f"[Client {client_id}] Connection error with {addr}: {e}")
        finally:
            try:
                conn.close()
                with self.client_lock:
                    self.active_clients -= 1
                print(f"[Client {client_id}] Connection closed for {addr}. Active clients: {self.active_clients}")
            except:
                pass

    def queue_inference(self, ir_data, vis_data, vis_microns, model_type, client_id):
        """Queue inference request and wait for result"""
        # Create a result container for this request
        result_event = threading.Event()
        result_container = {'result': None, 'error': None}
        
        # Create inference request
        request = {
            'ir_data': ir_data,
            'vis_data': vis_data,
            'vis_microns': vis_microns,
            'model_type': model_type,
            'client_id': client_id,
            'result_event': result_event,
            'result_container': result_container,
            'timestamp': time.time()
        }
        
        # Add to queue
        queue_size_before = self.inference_queue.qsize()
        self.inference_queue.put(request)
        
        if queue_size_before > 0:
            print(f"[Client {client_id}] Added to inference queue (position {queue_size_before + 1})")
        else:
            print(f"[Client {client_id}] Processing inference immediately")
        
        # Start inference worker if needed
        self._ensure_inference_worker()
        
        # Wait for result
        print(f"[Client {client_id}] Waiting for inference result...")
        result_event.wait()
        
        if result_container['error']:
            raise result_container['error']
        
        return result_container['result']

    def _ensure_inference_worker(self):
        """Ensure inference worker thread is running"""
        if not hasattr(self, '_inference_worker') or not self._inference_worker.is_alive():
            self._inference_worker = threading.Thread(target=self._inference_worker_loop, daemon=True)
            self._inference_worker.start()

    def _inference_worker_loop(self):
        """Worker loop that processes inference requests one at a time"""
        print("Inference worker started")
        
        while True:
            try:
                # Get next request from queue (blocks until available)
                request = self.inference_queue.get(timeout=60)  # 60 second timeout
                
                client_id = request['client_id']
                queue_wait_time = time.time() - request['timestamp']
                
                print(f"[Worker] Processing request for Client {client_id} (waited {queue_wait_time:.2f}s in queue)")
                
                try:
                    # Acquire inference lock to ensure only one inference at a time
                    with self.inference_lock:
                        print(f"[Worker] Starting inference for Client {client_id}...")
                        inference_start = time.time()
                        
                        result = self.run_inference(
                            request['ir_data'],
                            request['vis_data'], 
                            request['vis_microns'],
                            request['model_type']
                        )
                        
                        inference_time = time.time() - inference_start
                        print(f"[Worker] Inference completed for Client {client_id} in {inference_time:.2f}s")
                        
                        # Store result and notify client
                        request['result_container']['result'] = result
                        request['result_event'].set()
                        
                except Exception as e:
                    print(f"[Worker] Inference error for Client {client_id}: {e}")
                    request['result_container']['error'] = e
                    request['result_event'].set()
                
                # Mark task as done
                self.inference_queue.task_done()
                
            except queue.Empty:
                # No requests for 60 seconds, continue waiting
                continue
            except Exception as e:
                print(f"[Worker] Error in inference worker: {e}")
                continue

    def start_server(self):
        """Start optimized server with larger buffers and threading"""
        signal.signal(signal.SIGINT, self.signal_handler)
        
        # Start inference worker thread
        self._ensure_inference_worker()

        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        
        # Increase socket buffer sizes
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, SOCKET_SIZE)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, SOCKET_SIZE)
        
        sock.bind(('0.0.0.0', self.port))
        sock.listen(10)
        
        import socket as socket_module
        hostname = socket_module.gethostname()
        local_ip = '128.174.227.245'
        print(f"Server hostname: {hostname}")
        print(f"Server local IP: {local_ip}")
        print(f"Server listening on {local_ip}:{self.port} (accessible from any IP)")
        print("Make sure firewall allows connections on this port!")
        
        try:
            while True:
                conn, addr = sock.accept()
                print(f"Connection received from {addr[0]}:{addr[1]}")
                
                # Optimize client socket
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                conn.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                conn.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, CHUNK_SIZE)
                conn.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, CHUNK_SIZE)
                
                # Handle each client in a separate thread
                client_thread = threading.Thread(
                    target=self.handle_client_persistent,
                    args=(conn, addr),
                    daemon=True
                )
                client_thread.start()
                
        except KeyboardInterrupt:
            print("Server shutting down...")
        finally:
            sock.close()

    def preprocess_ir_data(self, ir_tensor):
        """Preprocess IR data similar to your original code"""
        ir_tensor = torch.clamp(ir_tensor, 0, 5)
        ir_tensor = ir_tensor / 1.0
        ir_tensor = (ir_tensor - 0.5) / 0.5
        return ir_tensor
    
    def preprocess_vis_data(self, vis_tensor, vis_microns_per_pixel):
        """Preprocess VIS data with proper scaling based on microns per pixel"""
        target_microns_per_pixel = 0.69
        scale_factor = vis_microns_per_pixel / target_microns_per_pixel
        
        _, original_h, original_w = vis_tensor.shape
        new_h = int(original_h * scale_factor)
        new_w = int(original_w * scale_factor)
        
        print(f"VIS scaling: {vis_microns_per_pixel:.2f} -> {target_microns_per_pixel:.2f} microns/pixel")
        print(f"VIS resize: {original_h}x{original_w} -> {new_h}x{new_w} (scale factor: {scale_factor:.3f})")
        
        vis_tensor = torch.nn.functional.interpolate(
            vis_tensor.unsqueeze(0),
            size=(new_h, new_w),
            mode='bilinear',
            align_corners=False
        ).squeeze(0)
        
        vis_tensor = torch.clamp(vis_tensor, 0, 1)
        return vis_tensor
    
    def run_inference(self, ir_data, vis_data=None, vis_microns_per_pixel=None, model_type=0):
        """Run inference on streaming data"""
        print(f"\n=== Starting Inference (Model Type: {model_type}) ===")
        inference_start = time.time()
        
        original_ir_h, original_ir_w = ir_data.shape[1], ir_data.shape[2]
        print(f"IR input shape: {ir_data.shape[1]}x{ir_data.shape[2]}x{ir_data.shape[0]}")
        
        if model_type == 0:
            model = self.netG_ir
            channels = 10
            ir_processed = self.preprocess_ir_data(ir_data)
            
            scale_factor = self.ir_microns_per_pixel / 0.69
            vis_h = int(original_ir_h * scale_factor)
            vis_w = int(original_ir_w * scale_factor)
            vis_processed = torch.zeros((3, vis_h, vis_w))
            r, c = vis_h, vis_w
            print(f"IR-only mode: Creating dummy VIS data {vis_h}x{vis_w}")
        else:
            model = self.netG_ir_vis
            channels = 13
            ir_processed = self.preprocess_ir_data(ir_data)
            vis_processed = self.preprocess_vis_data(vis_data, vis_microns_per_pixel)
            _, r, c = vis_processed.shape
            print(f"VIS processed shape: {vis_processed.shape[1]}x{vis_processed.shape[2]}x{vis_processed.shape[0]}")
        
        rn = int(np.ceil(r / self.fact))
        cn = int(np.ceil(c / self.fact))
        
        # Prepare batch processing
        Tensor2 = torch.FloatTensor
        DATA = torch.zeros(self.batch_size, channels, self.fact, self.fact, device=self.device)
        fhr = torch.zeros(1, 3, int(rn) * self.fact + 1, int(cn) * self.fact + 1).cpu().numpy()
        
        ir_batch = ir_processed.unsqueeze(0).type(Tensor2)
        vis_batch = vis_processed.unsqueeze(0).type(Tensor2)
        
        # Process patches
        patch_count = 0
        patches = []
        I = range(0, int(rn) * self.fact + 1, self.fact)
        J = range(0, int(cn) * self.fact + 1, self.fact)
        
        total_patches = (len(I)-1) * (len(J)-1)
        print(f"Processing {len(I)-1} x {len(J)-1} = {total_patches} patches...")
        
        for ii in range(len(I) - 1):
            for jj in range(len(J) - 1):
                # Extract IR patch
                xx = ir_batch[:, :, int(I[ii] * self.scaling_factor):int(I[ii+1] * self.scaling_factor), 
                             int(J[jj] * self.scaling_factor):int(J[jj+1] * self.scaling_factor)]
                
                pad_rows = int(self.fact * self.scaling_factor) - xx.shape[2] if xx.shape[2] < int(self.fact * self.scaling_factor) else 0
                pad_cols = int(self.fact * self.scaling_factor) - xx.shape[3] if xx.shape[3] < int(self.fact * self.scaling_factor) else 0
                xx = F.pad(xx, (0, pad_cols, 0, pad_rows), mode='constant', value=0)
                xx = F.interpolate(xx, size=(self.fact, self.fact), mode='bicubic', align_corners=True)
                
                # Extract VIS patch
                vv = vis_batch[:, :, int(I[ii]):int(I[ii+1]), int(J[jj]):int(J[jj+1])]
                pad_rows = self.fact - vv.shape[2] if vv.shape[2] < self.fact else 0
                pad_cols = self.fact - vv.shape[3] if vv.shape[3] < self.fact else 0
                vv = F.pad(vv, (0, pad_cols, 0, pad_rows), mode='constant', value=0)
                
                # Prepare input data
                if model_type == 1:
                    bands = ir_batch.shape[1]
                    DATA[patch_count, :bands, :, :] = xx
                    DATA[patch_count, bands:, :, :] = vv
                else:
                    DATA[patch_count, :10, :, :] = xx
                
                patches.append((ii, jj))
                patch_count += 1
                
                # Process batch when full or at end
                if patch_count == self.batch_size or (ii == len(I)-2 and jj == len(J)-2):
                    try:
                        output = model(DATA[:patch_count]).squeeze() * 0.5 + 0.5
                        output = output.cpu().numpy()
                        
                        if len(output.shape) == 3:
                            output = output[np.newaxis, ...]
                        
                        # Place patches in output
                        for idx, (pi, pj) in enumerate(patches):
                            fhr[0, :, int(I[pi]):int(I[pi+1]), int(J[pj]):int(J[pj+1])] = output[idx]
                        
                        patch_count = 0
                        patches = []
                        
                    except Exception as e:
                        print(f"Error during inference: {e}")
                        raise e
        
        # Trim to actual size
        fhr = fhr[:, :, :r, :c]
        result = (np.transpose(fhr[0], (1, 2, 0)) * 255).astype(np.uint8)
        
        total_inference_time = time.time() - inference_start
        print(f"=== Inference Complete ===")
        print(f"Total inference time: {total_inference_time:.2f} seconds")
        print(f"Output shape: {result.shape}")
        print(f"Average time per patch: {total_inference_time/total_patches:.3f}s")
        
        return result

if __name__ == '__main__':
    # Initialize server
    server = StreamingInferenceServer(
        model_path_ir='../inference-project/saved_models/20_net_G.pth',
        model_path_ir_vis='../inference-project/saved_models/15_net_G.pth',
        port=8080,
        batch_size=4
    )
    
    # Start server
    server.start_server()