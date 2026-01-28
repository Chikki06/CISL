# Inference Project

This project implements a neural network model for image processing using attention mechanisms. The model is built on a ResNet backbone and is designed to handle custom datasets of images.

## Project Structure

```
inference-project
├── src
│   ├── models
│   │   ├── attention.py       # Contains attention mechanisms (ChannelAttention, SpatialAttention, CBAM)
│   │   ├── generator.py       # Defines the generator model (AttGenerator_ResNet50_SkipCon)
│   │   └── layers.py          # Utility layers (IntermediateLayerGetter, Flatten, Up)
│   ├── data
│   │   └── dataset.py         # Custom dataset for loading images (ImageDataset_biopsies)
│   ├── utils
│   │   ├── image_utils.py     # Utility functions for image processing
│   │   └── file_utils.py      # Utility functions for file handling
│   └── main.py                # Entry point for the application
├── tests
│   └── __init__.py            # Package indicator for tests
├── requirements.txt            # Project dependencies
└── README.md                  # Project documentation
```

## Setup Instructions

1. Clone the repository:
   ```
   git clone <repository-url>
   cd inference-project
   ```

2. Install the required packages:
   ```
   pip install -r requirements.txt
   ```

## Usage

To run the inference process, execute the following command:
```
python src/main.py
```

## Contributing

Contributions are welcome! Please feel free to submit a pull request or open an issue for any suggestions or improvements.

## License

This project is licensed under the MIT License. See the LICENSE file for more details.